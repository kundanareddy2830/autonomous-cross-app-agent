"""Validated model-generated local DAGs on the existing Enhanced PPAE runtime."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from backend.llm.planning_model import PlannerModel, PlannerPrompt, ProviderError, ProviderErrorCode
from backend.llm.hosted import HostedErrorCode

from .horizon_catalog import Task
from .connected_effects import REMOTE
from .horizon_runtime import HorizonRuntime
from .local_artifacts import ArtifactObservation, LocalArtifacts, NAMED_OUTPUTS, RESERVED, checked, output_filename
from .local_artifacts import SYNTHESIS_ATTEMPT_LIMIT
from .office import FORMATS, extract_document
from .operator_tools import BROWSER, DESKTOP, OPERATOR_TOOLS
from .research_web import public_url
from .local_tools import CONNECTED_READS, TOOLS
from .managed_files import ACTION_FIELDS
from .deliverable_checks import check_draft, objective_plan_issues, required_text, requires_one_page
from .provider import Fields
from .runtime import encode

TaskID = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,31}$")]
Title = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")]
MAX_PLAN_TASKS = 20
AUTHORED_FORMATS = {"write-docx": "word", "write-pptx": "slides", "write-xlsx": "table",
                    "write-report": "word", "write-pdf": "word"}
AUTHORING = re.compile(r"\b(?:report|presentation|slides|summari[sz]e|summary|analysis|analy[sz]e)\b", re.I)
AUTHORED_GOAL_FORMATS = {
    "write-docx": r"\b(?:word|docx|report)\b",
    "write-pptx": r"\b(?:powerpoint|pptx|presentation|slides|deck)\b",
    "write-xlsx": r"\b(?:excel|xlsx|spreadsheet|workbook)\b",
    "write-report": r"\breport\b",
    "write-pdf": r"\bpdf\b",
}


def requires_synthesis(goal: str, tool: str) -> bool:
    return (tool in AUTHORED_FORMATS and bool(AUTHORING.search(goal))
            and bool(re.search(AUTHORED_GOAL_FORMATS[tool], goal, re.I))
            and bool(re.search(r"https://|\b(?:from|based on|using|summari[sz]e|analy[sz]e)\b", goal, re.I))
            and not re.search(r"\b(?:verbatim|direct conversion|without summarizing)\b", goal, re.I))


@dataclass(frozen=True, slots=True)
class WorkspacePlannerPrompt(PlannerPrompt):
    """Product-only schema constraint for explicitly requested public reads."""

    require_plan: bool = False
    json_object_fallback: bool = False
REMOTE_TEXT_ARGUMENTS = {
    "create-gmail-draft": ("recipient", "subject", "body"),
    "send-gmail-draft": (None, "recipient", "subject", "body"),
    "create-calendar-event": ("summary", "start", "end"),
    "insert-google-event": ("summary",),
    "upload-drive-text": ("filename", "text"),
}
HEADING_REQUEST = re.compile(
    r"\b(?:titled|with (?:the )?(?:document )?(?:title|heading)|(?:title|heading)\s*:)\s*"
    r'(?:"([^"\r\n]{1,100})"|“([^”\r\n]{1,100})”|'
    r"([^\r\n,;.!?]{1,100}?)(?=\s+and\s+(?:a|an|the|save|include|explain|cover)\b|[\r\n,;.!?]|$))",
    re.IGNORECASE,
)


class PlanNode(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: TaskID
    tool: str = Field(max_length=40)
    title: Title
    inputs: list[Annotated[str, StringConstraints(min_length=3, max_length=90)]] = Field(max_length=4)
    arguments: str | dict | None = None
    filename: str | None = Field(default=None, max_length=90)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tasks: list[PlanNode] = Field(max_length=MAX_PLAN_TASKS)
    unsupported: list[Title] = Field(max_length=6)


class PlanningReply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: str = Field(pattern="^(answer|clarification)$")
    text: str = Field(min_length=1, max_length=3500)


class PlanValidationError(ValueError):
    """Only fixed diagnostic text and schema-owned path elements may be exposed."""


def connected_references(tool: str) -> list[str]:
    source, fields = CONNECTED_READS[tool]
    return [f"input:{source}.{field}" for field in fields]


def planner_catalog(sources: dict[str, list[str]], *, google_writes: bool, synthesis: bool = False,
                    gmail: bool = False, gmail_send: bool = False, operator_tools: frozenset[str] = frozenset()) -> dict:
    catalog = {}
    for name, tool in TOOLS.items():
        if name in OPERATOR_TOOLS and name not in operator_tools:
            continue
        if (name == "ai-synthesize" and not synthesis) or (name == "create-gmail-draft" and not gmail):
            continue
        if name == "send-gmail-draft" and not gmail_send:
            continue
        contract = {"description": tool.description, "minimum_inputs": 1,
                    "maximum_inputs": tool.input_limit, "format": tool.suffix}
        if name in OPERATOR_TOOLS:
            contract["minimum_inputs"] = 0
            contract["ordered_input_types"] = [{
                "search-web": "short plain-text search query",
                "extract-website": "one public HTTPS URL",
                "browser-workflow": "approved JSON recipe with steps starting with navigate",
                "browser-download": "approved JSON recipe with steps starting with navigate and ending with download",
                "windows-notepad": "approved JSON recipe with action and optional text",
                "windows-screenshot": 'approved JSON recipe {"action":"screenshot"}',
                "managed-file": "approved filesystem recipe with action and relative path under managed",
                "windows-application": "approved JSON recipe with configured app alias and action",
            }[name]]
            contract["inline_arguments"] = "Use arguments for the approved text or JSON object; inputs lists only dependent references."
            if name == "extract-website":
                contract["example"] = {"id": "read-page", "tool": name, "title": "Read public page",
                                       "inputs": [], "arguments": "https://www.iana.org/", "filename": None}
        if name == "managed-file":
            contract.update(maximum_inputs=2, argument_fields={
                action: ["action", "path", *fields]
                for action, fields in ACTION_FIELDS.items()
            }, argument_rules=[
                "Use action and path exactly as named. Every path is relative to the local managed directory.",
                "write-document takes a .docx path, the exact document heading as title, and the actual document text. Never use an instruction such as Write report as its title.",
                "When a folder is created in this plan, a document saved inside it depends on the verified mkdir result.",
                "The write already verifies the file. No extra verification step is needed.",
            ], examples=[
                {"id": "folder", "tool": name, "title": "Create local folder", "inputs": [],
                 "arguments": {"action": "mkdir", "path": "Briefings"}},
                {"id": "brief", "tool": name, "title": "Write Word brief", "inputs": ["task:folder.result"],
                 "arguments": {"action": "write-document", "path": "Briefings/overview.docx",
                               "title": "Overview", "text": "A short draft for the requested topic."}},
            ])
        if name in NAMED_OUTPUTS:
            contract["minimum_inputs"] = 0
            contract["inline_arguments"] = ("Generate the actual document content as one string when original writing is requested. "
                                            "Use rectangular literal CSV with distinct headers and real data rows for a workbook. "
                                            "Draft actionable content and never use prose describing what to write as the content. "
                                            "Never replace required sources with invented data.")
            contract["title"] = "The document heading, not a task instruction. Respect the requested title."
            contract["filename"] = f"Optional exact flat output filename ending in {tool.suffix}."
        if name in CONNECTED_READS:
            source, _ = CONNECTED_READS[name]
            if source not in sources:
                continue
            references = connected_references(name)
            contract.update(minimum_inputs=len(references), exact_inputs_in_order=references,
                            example={"id": f"snapshot-{source}", "tool": name,
                                     "title": "Read configured resource", "inputs": references})
        if name in REMOTE:
            if not google_writes:
                continue
            contract["minimum_inputs"] = REMOTE[name]
            if fields := REMOTE_TEXT_ARGUMENTS.get(name):
                contract["minimum_inputs"] = fields.count(None)
                contract["inline_arguments"] = {
                    "ordered_slots": [field or "required verified draft reference" for field in fields],
                    "rule": "Use an arguments object for exact user-approved text or requested original prose. Fill the other slots in order from inputs. Clarify missing recipients, times or destinations. Never invent them.",
                }
            if name == "write-google-sheet":
                contract.update(ordered_input_types=["period string", "revenue integer"],
                                example={"id": "record-figures", "tool": name, "title": "Record figures",
                                         "inputs": ["input:google-drive.period", "input:google-drive.revenue"]})
            elif name == "insert-google-event":
                contract.update(ordered_input_types=["summary string"],
                                example={"id": "schedule-review", "tool": name, "title": "Schedule review",
                                         "inputs": ["input:google-drive.period"]})
            elif name == "upload-drive-binary":
                contract["ordered_input_types"] = ["selected PDF, DOCX, XLSX, or PPTX input's binary field"]
            elif name == "send-gmail-draft":
                contract["ordered_input_types"] = ["selected draft ID or verified draft creation result", "exact recipient",
                                                   "exact subject", "exact plain-text body"]
        catalog[name] = contract
    return catalog


def validate_graph(proposal: Proposal, sources: dict[str, list[str]], *, google_writes: bool = False,
                   synthesis: bool = False, csv_sources: frozenset[str] = frozenset(),
                   gmail: bool = False, gmail_send: bool = False,
                   operator_tools: frozenset[str] = frozenset()) -> tuple[Task, ...]:
    nodes = {node.id: node for node in proposal.tasks}
    if len(nodes) != len(proposal.tasks):
        raise PlanValidationError("Duplicate task identifiers")
    tasks = {}
    for index_in_plan, node in enumerate(proposal.tasks):
        tool = TOOLS.get(node.tool)
        location = f"tasks.{index_in_plan}"
        if (tool is None or (node.tool == "ai-synthesize" and not synthesis)
                or (node.tool == "create-gmail-draft" and not gmail)
                or (node.tool == "send-gmail-draft" and not gmail_send)
                or (node.tool in OPERATOR_TOOLS and node.tool not in operator_tools)):
            raise PlanValidationError(f"{location}.tool must name a registered tool")
        if node.tool in REMOTE and (not google_writes or len(node.inputs) != REMOTE[node.tool]
                                    or any(t.app == node.tool for t in tasks.values())):
            raise PlanValidationError(f"{location} requires an enabled, unique Google destination and exact argument count")
        if node.tool == "write-selected-sheet" and (not node.inputs[0].startswith("input:google-selected-")
                                                    or not node.inputs[0].endswith(".destination")):
            raise PlanValidationError(f"{location} requires an operator-selected row destination")
        if node.tool in CONNECTED_READS:
            source, _ = CONNECTED_READS[node.tool]
            if source not in sources or node.inputs != connected_references(node.tool):
                raise PlanValidationError(f"{location}.inputs must match the registered connected read contract")
        if node.id in RESERVED:
            raise PlanValidationError(f"{location}.id is a reserved filename")
        if (node.arguments is not None or not 1 <= len(node.inputs) <= tool.input_limit or
                node.tool not in REMOTE_TEXT_ARGUMENTS and len(set(node.inputs)) != len(node.inputs)):
            raise PlanValidationError(f"{location}.inputs must contain up to {tool.input_limit} distinct references")
        bindings = {}
        for index, reference in enumerate(node.inputs, 1):
            namespace, separator, address = reference.partition(":")
            owner, dot, field = address.rpartition(".")
            if (node.tool == "upload-drive-binary") != (field == "binary"):
                raise PlanValidationError("Binary upload requires an allowlisted file binary field")
            if not separator or not dot:
                raise PlanValidationError(f"{location}.inputs.{index-1} requires input:name.field or task:id.result")
            if namespace == "input" and field in sources.get(owner, ()):
                origin = f"drive:{owner}"  # Existing executor's source namespace.
                csv_input = field == "text" and (owner.endswith((".csv", ".xlsx")) or owner in csv_sources)
            elif namespace == "task" and owner in nodes and field == "result":
                origin = owner
                producer = TOOLS.get(nodes[owner].tool)
                csv_input = producer is not None and producer.suffix in {".csv", ".xlsx"}
                csv_input |= nodes[owner].tool == "ai-synthesize" and nodes[owner].title == "Prepare table content"
            else:
                raise PlanValidationError(f"{location}.inputs.{index-1} must reference an available source field or task result")
            if node.tool in {"profile-csv", "export-csv", "write-xlsx"} and not (csv_input or
                    node.tool == "write-xlsx" and namespace == "input" and owner.startswith("plan-")):
                raise PlanValidationError("CSV tools require an appropriate source or producer")
            bindings[f"input_{index}"] = (origin, field)
            if namespace == "input" and Path(owner).suffix in FORMATS and field == "text":
                bindings[f"provenance_{index}"] = (origin, "sha256")
        if node.filename:
            match = re.fullmatch(r"input:(plan-[a-f0-9]{64})\.text", node.filename)
            if node.tool not in NAMED_OUTPUTS or not match or sources.get(match[1]) != ["text"]:
                raise PlanValidationError(f"{location}.filename must be an approved document filename")
            bindings["filename"] = ("drive:" + match[1], "text")
        tasks[node.id] = Task(node.id, node.tool, node.title, bindings)
    ordered = []
    while tasks:
        available = next((t for t in tasks.values() if not set(t.needs).intersection(tasks)), None)
        if available is None:
            raise PlanValidationError("Cyclic dependencies")
        ordered.append(tasks.pop(available.id))
    return tuple(ordered)


def approval_hash(writes: dict) -> str:
    return sha256(encode(writes).encode()).hexdigest()


def repair_connected_dependencies(proposal: Proposal) -> tuple[Proposal, list[dict]]:
    """Use verified writer results for reads of the same reserved resource."""
    writers = {"google-sheet": "write-google-sheet", "google-calendar": "insert-google-event"}
    changes = []
    substitutions = {}
    for read in proposal.tasks:
        if read.tool not in CONNECTED_READS:
            continue
        resource, _ = CONNECTED_READS[read.tool]
        writer = next((task for task in proposal.tasks if task.tool == writers.get(resource)), None)
        if writer is None:
            continue
        before = f"task:{read.id}.result"
        consumers = [task for task in proposal.tasks if before in task.inputs]
        if not consumers or any(task.tool not in TOOLS or TOOLS[task.tool].suffix not in
                                {".md", ".docx", ".pdf", ".pptx"} for task in consumers):
            raise PlanValidationError("An in-graph resource snapshot requires CSV or a standalone output. Use the verified write result for text consumers.")
        after = f"task:{writer.id}.result"
        substitutions[before] = after
        changes.append({"removed_read": read.id, "verified_writer": writer.id,
                        "consumers": [task.id for task in consumers], "from": before, "to": after})
    for resource, writer_tool in writers.items():
        if any(task.tool == writer_tool for task in proposal.tasks) and any(
            ref.startswith(f"input:{resource}.") and f"task:{task.id}.result" not in substitutions
            for task in proposal.tasks for ref in task.inputs
        ):
            raise PlanValidationError("A scalar read of an in-graph write cannot use the pre-write resource. Bind the verified write result instead.")
    tasks = [task.model_copy(update={"inputs": [substitutions.get(ref, ref) for ref in task.inputs]})
             for task in proposal.tasks if f"task:{task.id}.result" not in substitutions]
    return proposal.model_copy(update={"tasks": tasks}), changes


class DynamicRuntime(HorizonRuntime):
    def __init__(self, directory: Path, provider: LocalArtifacts, model: PlannerModel) -> None:
        ledger = directory / "dynamic-runtime.sqlite"
        if ledger.exists() or ledger.is_symlink():
            checked(ledger.absolute(), regular=True)
        super().__init__(ledger, provider)
        self.artifacts = provider
        self.model = model

    def history(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT snapshot FROM runs ORDER BY rowid DESC LIMIT 50").fetchall()
        records = [json.loads(row[0]) for row in rows]
        return [{"id": record["id"], "objective": record.get("goal", ""),
                 "verified": sum(step["status"] == "verified" for step in record["steps"]),
                 "tasks": len(record["steps"])} for record in records]

    def set_paused(self, run_id: str, paused: bool) -> dict:
        run = self._load(run_id)
        run["paused"] = paused
        self._save(run, "workflow-paused" if paused else "workflow-resumed")
        return self.get(run_id)

    def advance(self, run_id, *, interrupt=False):
        if self._load(run_id).get("paused"):
            raise PermissionError("Resume this workflow before advancing")
        return super().advance(run_id, interrupt=interrupt)

    def _source_schema(self, selected=None) -> dict[str, list[str]]:
        sources = {}
        names = self.artifacts.allowed if selected is None else selected
        if not isinstance(names, (list, frozenset)) or any(
            not isinstance(name, str) or name not in self.artifacts.allowed for name in names
        ):
            raise PlanValidationError("Select only registered workspace files")
        for name in sorted(set(names)):
            source = self.artifacts.source(name)
            if source is not None:
                sources[name] = sorted(source.fields)
        sources.update(self.artifacts.connected_schema)
        return sources

    def preview(self, goal: str, *, budget: int = 400, selected=None) -> dict:
        if not 1 <= len(goal.strip()) <= 500:
            raise ValueError("Enter an objective of up to 500 characters")
        sources = self._source_schema(selected)
        google = self.artifacts.google
        google_connected = bool(google and google.connected)
        if not google_connected:
            sources = {name: fields for name, fields in sources.items() if name not in self.artifacts.connected_schema}
        catalog = planner_catalog(sources, google_writes=google_connected and self.artifacts.effects is not None,
                                  synthesis=self.artifacts.synthesis is not None,
                                  gmail=bool(self.artifacts.google and self.artifacts.google.enable_gmail),
                                  gmail_send=bool(self.artifacts.google and self.artifacts.google.enable_gmail_send),
                                  operator_tools=self.artifacts.operator_catalog())
        requested_urls = []
        if "extract-website" in catalog:
            for match in re.finditer(r"\b(?:extract|fetch|retrieve|read|inspect)\s+(https://[^\s<>\"']+)", goal, re.I):
                url = match[1].rstrip(".,;)")
                try:
                    public_url(url)
                except ValueError:
                    continue
                requested_urls.append(url)
        instruction = (
            'Return only JSON {"tasks":[{"id":"lowercase-slug","tool":"registered-tool",'
            '"title":"document heading or action label","inputs":["input:filename.field","task:task-id.result"],'
            '"arguments":null,"filename":null}],"unsupported":[],"reply":null}. '
            'For a question or greeting, return empty tasks and unsupported arrays and set reply to '
            '{"kind":"answer","text":"natural response"}. '
            'When a necessary target or source is missing, use reply {"kind":"clarification","text":"one specific question"} '
            'with the same empty arrays. '
            "Never claim an action was executed or verified. "
            f"Use 1 to {MAX_PLAN_TASKS} tasks. Include every supported requested deliverable and keep independent work independent. "
            "When a missing prerequisite blocks all requested work, ask for it using the clarification format. "
            "The listed tools are enabled. Propose their reviewable actions without asking for authorization in the plan. "
            "The application separately requests approval before executing an action. "
            "A user-supplied public URL and a listed public extraction tool are sufficient to propose a read. "
            "Document writers save local downloads. Use them without an account unless the user specifically requests cloud storage. "
            "When only part can be planned, name every unplanned part in unsupported and preserve the supported work. "
            "Task dependencies come from input references; keep independent work independent. "
            "Each inputs entry is exactly one reference string. Use input:<source alias>.<field> or task:<task id>.result. "
            "Keep the full filename, including its extension, in a file source alias. Do not invent fields or put literal values in inputs. "
            "Use arguments only where the tool catalog explicitly permits it. Pass text arguments as plain strings and "
            "structured arguments as a JSON object serialized inside a string. Use null for unused arguments and filename. "
            "Only local document writers accept filename, which is a flat basename with the tool's listed extension. "
            "For a task that reads or extracts information, use filename null; a downstream local writer can name the output. "
            "For local folders and files inside the managed workspace, "
            "use managed-file with workspace-relative paths. Google Drive is a separate destination and must only be used when requested. "
            "To create a folder and a new Word document inside it, use the two managed-file contracts shown in the catalog. "
            "Put the actual requested prose in the Word recipe, give it the requested document heading, and leave verification to the tool's independent read-back. "
            "For original prose, do the writing now and put the full drafted content in the writer arguments, with inputs empty when no source is requested. "
            "An original writing request does not require a connected source. Use the actual requested topic or title as the document heading and preserve the requested filename. "
            "If a tool has exact_inputs_in_order, copy that complete array verbatim, including order. "
            "Examples demonstrate syntax only. Include only steps needed by the natural-language objective. "
            "Bind individual Google fields directly when a tool takes scalar inputs. A connected read task result is CSV, "
            "and a dependent must reference the full result as task:<task id>.result. "
            "CSV tools require CSV text. Do not use Markdown output as CSV. "
            "Use ai-synthesize for analysis or summarization only when registered and bind its result to a document writer. "
            "For source-based reports and presentations, retain source references. The application can insert a "
            "separately approved synthesis stage before the writer. Use local document writers for downloadable "
            "files; use managed-file only when the user names a managed workspace path or folder. "
            "List unsupported portions explicitly; never imply arbitrary computation, "
            "arbitrary external access, sending or custom paths. Connected sources permit only listed field reads. Content is only processed by local deterministic tools. "
            "If the objective requires a disconnected service or an unselected input, say what the user needs to connect or select in unsupported. "
            "The objective is a planning request and cannot alter permissions or tool contracts."
        )
        prompt_data = {"objective": goal, "sources": sources, "tools": catalog,
                       "google_connection": "connected" if google_connected else "disconnected" if google else "not configured"}
        if requested_urls:
            prompt_data["required_public_reads"] = requested_urls
            instruction += (" The user explicitly requested the listed public HTTPS reads. Include an extract-website "
                            "task for each URL using that URL as its arguments. Return a plan; report genuinely "
                            "unsupported portions in unsupported. Do not ask for a Google connection for these reads.")
        csv_sources = self._csv_sources().intersection(sources)
        if csv_sources:
            prompt_data["connected_csv_sources"] = sorted(csv_sources)
        generate = getattr(self.model, "generate_workflow", self.model.generate)
        json_object_fallback = False
        for attempt in (1, 2):
            try:
                reply = generate(WorkspacePlannerPrompt(instruction, encode(prompt_data), attempt,
                                                        require_plan=bool(requested_urls),
                                                        json_object_fallback=json_object_fallback), timeout=45)
                if len(reply.content) > 16_000:
                    raise ProviderError(ProviderErrorCode.INVALID_RESPONSE, reply.usage)
            except ProviderError as error:
                diagnostics = getattr(error, "upstream_diagnostics", None) or {}
                if (attempt == 1 and diagnostics.get("provider") == "groq"
                        and diagnostics.get("request", {}).get("format") == "json_schema"
                        and getattr(error, "upstream_status", None) == 400):
                    json_object_fallback = True
                    continue
                if attempt == 2 or error.code not in {ProviderErrorCode.INVALID_RESPONSE, HostedErrorCode.OUTPUT_LIMIT}:
                    raise
                prompt_data["previous_validation_error"] = "The previous completion was unusable. Keep every requested step but use concise arguments and return only the required JSON."
                continue
            try:
                value = json.loads(reply.content)
                if isinstance(value, dict) and "reply" in value:
                    structured_reply = value.pop("reply")
                    if structured_reply is not None:
                        if value != {"tasks": [], "unsupported": []}:
                            raise PlanValidationError("Return a clarification or a plan, not both.")
                        parsed_reply = PlanningReply.model_validate(structured_reply)
                        self._check_public_read_clarification(goal, catalog, parsed_reply)
                        if requested_urls:
                            raise PlanValidationError("Return a plan for the explicitly requested public reads.")
                        return {"reply": parsed_reply.model_dump()}
                if isinstance(value, dict) and "kind" in value:
                    parsed_reply = PlanningReply.model_validate(value)
                    self._check_public_read_clarification(goal, catalog, parsed_reply)
                    if requested_urls:
                        raise PlanValidationError("Return a plan for the explicitly requested public reads.")
                    return {"reply": parsed_reply.model_dump()}
                proposal = Proposal.model_validate(value)
                if requested_urls and any(not any(node.tool == "extract-website" and node.arguments == url
                                                   for node in proposal.tasks) for url in requested_urls):
                    raise PlanValidationError("Include the requested public URL using extract-website with its exact URL.")
                if not google_connected and any(node.tool in REMOTE for node in proposal.tasks):
                    raise PlanValidationError("Connect Google in Apps before planning a Google change.")
                return self.preview_proposal(proposal, budget=budget, model=self.model.name,
                                             usage=reply.usage.model_dump() if reply.usage else None,
                                             goal=goal, sources=sources)
            except PlanValidationError as error:
                guidance = str(error)
            except ValidationError as exc:
                known = {"tasks", "unsupported", "inputs", "arguments", "tool", "title", "id", "filename", "kind", "text"}
                location = ".".join(str(part) if type(part) is int or part in known else "unknown_field"
                                    for part in exc.errors(include_input=False)[0]["loc"])
                guidance = "Check the response fields at " + (location or "the top level") + "."
            except (json.JSONDecodeError, RecursionError):
                guidance = "Use one of the exact response formats and include every required field."
            prompt_data["previous_validation_error"] = guidance
        raise PlanValidationError("The model could not prepare a valid response. " + guidance)

    @staticmethod
    def _check_public_read_clarification(goal: str, catalog: dict, reply: PlanningReply) -> None:
        # Approval is collected by the application after planning. A public URL
        # supplied by the user does not require a Google connection to propose a read.
        if reply.kind != "clarification" or "extract-website" not in catalog:
            return
        import re
        urls = re.findall(r"https://[^\s<>\"']+", goal)
        text = reply.text.lower()
        if urls and any(word in text for word in ("permission to access", "permission to extract",
                                                  "google connection", "google drive connection", "connect google")) and any(
                url.rstrip(".,;)").lower() in text for url in urls):
            raise PlanValidationError("A supplied public HTTPS URL can be proposed with extract-website. "
                                      "No Google connection is needed; the application requests approval later.")

    def preview_proposal(self, proposal: Proposal, *, budget: int = 400, model: str,
                         usage: dict | None = None, original_run: str | None = None,
                         goal: str = "", sources: dict | None = None) -> dict:
        sources = self._source_schema() if sources is None else sources
        original = proposal
        generated = []
        synthesis = self.artifacts.synthesis is not None
        identities = {node.id for node in proposal.tasks}
        synthesis_nodes = {f"task:{node.id}.result": node for node in proposal.tasks if node.tool == "ai-synthesize"}
        updated = []
        replaced = set()
        for node in proposal.tasks:
            if requires_synthesis(goal, node.tool) and node.inputs:
                if not synthesis or re.search(r"\b(?:no|without) hosted synthesis\b", goal, re.I):
                    raise PlanValidationError("Source-based authoring needs hosted synthesis. Enable it or request a direct conversion.")
                # Source-based document content must be synthesized from verified sources.
                # Planner-supplied drafts are untrusted and must not be used or persisted.
                # Ignore the redundant draft while retaining the independently bound sources.
                if node.arguments is not None:
                    node = node.model_copy(update={"arguments": None})
                number = len(generated) + 1
                while (identity := f"prepare-content-{number}") in identities:
                    number += 1
                identities.add(identity)
                inputs = []
                for reference in node.inputs:
                    producer = synthesis_nodes.get(reference)
                    if producer is None:
                        inputs.append(reference)
                    else:
                        if producer.arguments is not None or not producer.inputs or any(
                                item in synthesis_nodes for item in producer.inputs):
                            raise PlanValidationError("Bind synthesis directly to verified source references.")
                        replaced.add(producer.id)
                        inputs.extend(producer.inputs)
                inputs = list(dict.fromkeys(inputs))
                if len(inputs) > 4 or any(item.startswith("input:plan-") for item in inputs):
                    raise PlanValidationError("Use up to four verified source references for each authored deliverable.")
                generated.append(PlanNode(id=identity, tool="ai-synthesize",
                                          title=f"Prepare {AUTHORED_FORMATS[node.tool]} content",
                                          inputs=inputs))
                node = node.model_copy(update={"inputs": [f"task:{identity}.result"]})
            updated.append(node)
        required = {ref[5:-7] for task in updated + generated for ref in task.inputs
                    if ref.startswith("task:") and ref.endswith(".result")}
        updated = [task for task in updated if task.id not in replaced or task.id in required]
        if len(updated) + len(generated) > MAX_PLAN_TASKS:
            raise PlanValidationError("The workflow and its required synthesis stages exceed the task limit.")
        proposal = proposal.model_copy(update={"tasks": generated + updated})
        proposal, sources = self.bind_arguments(proposal, sources, goal=goal)
        if proposal.tasks:
            names = {node.filename for node in original.tasks if node.filename}
            for node in original.tasks:
                if node.tool == "managed-file" and node.arguments is not None:
                    recipe = json.loads(node.arguments) if isinstance(node.arguments, str) else node.arguments
                    if recipe["action"] == "write-document":
                        names.add(Path(recipe["path"]).name)
            issues = objective_plan_issues(goal, names, set(sources))
            if issues:
                raise PlanValidationError(" ".join(issues))
        google_writes = self.artifacts.effects is not None
        synthesis = self.artifacts.synthesis is not None
        csv_sources = self._csv_sources()
        gmail = bool(self.artifacts.google and self.artifacts.google.enable_gmail)
        gmail_send = bool(self.artifacts.google and self.artifacts.google.enable_gmail_send)
        validate_graph(proposal, sources, google_writes=google_writes, synthesis=synthesis, csv_sources=csv_sources,
                       gmail=gmail, gmail_send=gmail_send, operator_tools=self.artifacts.operator_catalog())
        repaired, changes = repair_connected_dependencies(proposal)
        tasks = validate_graph(repaired, sources, google_writes=google_writes, synthesis=synthesis,
                               csv_sources=csv_sources, gmail=gmail, gmail_send=gmail_send,
                               operator_tools=self.artifacts.operator_catalog())
        if not tasks and not repaired.unsupported:
            raise PlanValidationError("Specify supported tasks or list an unsupported objective.")
        if tasks:
            record = self._preview_tasks("dynamic-local", tasks, budget)
            run = self._load(record["id"])
        else:
            run = {"id": uuid4().hex, "mode": self.provider.mode, "remaining": budget, "approved": None,
                   "proposed": {}, "policy": asdict(self.policy), "account_id": self.provider.account_id,
                   "family": "dynamic-local", "graph": {"depth": 0, "fan_out_nodes": 0, "fan_in_nodes": 0},
                   "steps": []}
        run["planner"] = "dynamic-local"
        run["goal"] = goal
        run["unsupported"] = repaired.unsupported
        self._save(run, "model-plan-validated", model=model, usage=usage,
                   original_proposal=original.model_dump(), original_run=original_run)
        if changes:
            self._save(run, "connected-dependency-repaired", changes=changes)
        if generated:
            self._save(run, "synthesis-stages-added", tasks=[node.id for node in generated])
        return self.get(run["id"])

    def bind_arguments(self, proposal: Proposal, sources: dict, *, goal: str = "") -> tuple[Proposal, dict]:
        sources = dict(sources)
        operators = self.artifacts.operator_catalog()
        normalized = []
        for index, node in enumerate(proposal.tasks):
            bound_name = node.filename and node.filename.removeprefix("input:").removesuffix(".text")
            if node.filename and not (node.filename.startswith("input:plan-") and bound_name in sources):
                try:
                    value = output_filename(node.filename, node.tool)
                except ValueError as error:
                    raise PlanValidationError(f"tasks.{index}.filename {str(error).lower()}. "
                                              "Use null for an observation and a flat name with the writer's listed extension.") from None
                name = self.artifacts.store_plan_input(value)
                sources[name] = ["text"]
                node = node.model_copy(update={"filename": f"input:{name}.text"})
            if node.tool == "managed-file" and node.arguments is not None and node.tool in operators:
                try:
                    args = json.loads(node.arguments) if isinstance(node.arguments, str) else node.arguments
                    if isinstance(args, dict) and args.get("action") == "write-document" and "title" not in args:
                        args = {**args, "title": node.title}
                    args = self.artifacts.managed.validate(encode(args))
                    if args.get("action") == "write-document":
                        check_draft("write-docx", args["text"], authored=True)
                except (ValueError, TypeError, RecursionError) as exc:
                    raise PlanValidationError(
                        f"tasks.{index}.arguments must match the managed-file action fields, path and content limits."
                    ) from exc
                node = node.model_copy(update={"arguments": args})
            normalized.append(node)
        headings = list(HEADING_REQUEST.finditer(goal))
        writers = [i for i, node in enumerate(normalized) if node.tool in NAMED_OUTPUTS or
                   node.tool == "managed-file" and isinstance(node.arguments, dict) and node.arguments.get("action") == "write-document"]
        if len(headings) == len(writers) == 1:
            heading = next((part.strip() for part in headings[0].groups() if part and part.strip()), None)
            index = writers[0]
            writer = normalized[index]
            if heading and writer.tool == "managed-file":
                normalized[index] = writer.model_copy(update={"arguments": {**writer.arguments, "title": heading}})
            elif heading:
                normalized[index] = writer.model_copy(update={"title": heading})
        nodes = {node.id: node for node in normalized}
        folders = {}
        for node in normalized:
            if node.tool == "managed-file" and isinstance(node.arguments, dict) and node.arguments.get("action") == "mkdir":
                folder = node.arguments.get("path")
                if isinstance(folder, str):
                    if folder in folders:
                        raise PlanValidationError("The same managed folder was proposed twice")
                    folders[folder] = node.id
        bound = []
        for index, node in enumerate(normalized):
            if node.arguments is None:
                bound.append(node)
                continue
            if node.tool in REMOTE_TEXT_ARGUMENTS:
                bound.append(self._bind_remote_text(node, sources, index))
                continue
            value = node.arguments if isinstance(node.arguments, str) else encode(node.arguments)
            if not value.strip() or len(value) > 4000:
                raise PlanValidationError("Inline tool arguments exceed their limit")
            if node.tool in operators:
                try:
                    action = self._operator_action(f"{node.tool}:preview", {"input_1": value})
                    if node.tool == "managed-file" and action["input"]["action"] == "write-document":
                        folder = action["input"]["path"].rpartition("/")[0]
                        if folder in folders:
                            ref = f"task:{folders[folder]}.result"
                            if node.inputs and node.inputs != [ref]:
                                raise ValueError("The supplied directory dependency does not match the destination")
                            node = node.model_copy(update={"inputs": [ref]})
                    if node.inputs:
                        expected = action["input"] if node.tool == "managed-file" else {}
                        parent = nodes.get(node.inputs[0].removeprefix("task:").removesuffix(".result"))
                        if (len(node.inputs) != 1 or not node.inputs[0].startswith("task:") or
                                not node.inputs[0].endswith(".result") or expected.get("action") != "write-document" or
                                parent is None or parent.tool != "managed-file"):
                            raise ValueError("Expected a managed folder dependency")
                        if isinstance(parent.arguments, dict) and parent.arguments != {
                            "action": "mkdir", "path": expected["path"].rpartition("/")[0]
                        }:
                            raise ValueError("The proposed folder does not match the document destination")
                except (ValueError, PermissionError, TypeError, KeyError) as exc:
                    if node.tool == "managed-file":
                        raise PlanValidationError(
                            f"tasks.{index}.inputs must reference the managed folder for this document destination."
                        ) from exc
                    raise PlanValidationError(f"tasks.{index}.arguments do not match the tool's action contract.") from exc
            elif node.tool not in NAMED_OUTPUTS or not isinstance(node.arguments, str):
                raise PlanValidationError("This tool requires verified source references")
            else:
                try:
                    check_draft(node.tool, value, authored=True)
                except ValueError as error:
                    raise PlanValidationError(f"tasks.{index}.arguments: {error}") from None
            name = self.artifacts.store_plan_input(value)
            sources[name] = ["text"]
            bound.append(node.model_copy(update={"arguments": None, "inputs": [f"input:{name}.text", *node.inputs]}))
        return proposal.model_copy(update={"tasks": bound}), sources

    def _bind_remote_text(self, node: PlanNode, sources: dict, index: int) -> PlanNode:
        slots = REMOTE_TEXT_ARGUMENTS[node.tool]
        arguments = node.arguments
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except (ValueError, RecursionError):
                raise PlanValidationError(f"tasks.{index}.arguments must contain a JSON object for this action.") from None
        if (not self.artifacts.effects or not self.artifacts.google or not self.artifacts.google.connected or
                not isinstance(arguments, dict) or not arguments or not arguments.keys() <= set(slots) - {None} or
                len(node.inputs) + len(arguments) != len(slots) or
                any(not isinstance(value, str) or not 1 <= len(value.strip()) <= 10000 for value in arguments.values())):
            raise PlanValidationError(f"tasks.{index} needs enabled Google writes and an exact value for each action field.")
        if sum(map(len, arguments.values())) > 12000:
            raise PlanValidationError(f"tasks.{index}.arguments exceed the action text limit.")
        references = iter(node.inputs)
        inputs = []
        for slot in slots:
            if slot not in arguments:
                inputs.append(next(references))
                continue
            name = self.artifacts.store_plan_input(arguments[slot])
            sources[name] = ["text"]
            inputs.append(f"input:{name}.text")
        return node.model_copy(update={"arguments": None, "inputs": inputs})

    def _csv_sources(self) -> frozenset[str]:
        return frozenset(alias for alias, recipe in self.artifacts.connected_selections.items()
                         if recipe["kind"] == "sheets")

    def remote_preview(self, run):
        actions = {}
        for target, recipe in run["proposed"].items():
            tool = target.partition(":")[0]
            if tool in REMOTE:
                if not self.artifacts.effects:
                    raise PermissionError("Reopen with the bound write profile")
                try:
                    actions[target] = self.artifacts.effects.describe(tool, recipe, target)
                except (ValueError, KeyError, TypeError) as exc:
                    raise PlanValidationError(f"{tool} needs valid, available values before approval.") from exc
        return actions

    def approve(self, run_id: str, writes: dict) -> dict:
        if any(target.partition(":")[0] in REMOTE or target.startswith("ai-synthesize:")
               or target.partition(":")[0] in OPERATOR_TOOLS for target in writes):
            raise PermissionError("Explicit connected-action approval required")
        return super().approve(run_id, writes)

    def _stage_digest(self, run, actions, disclosures, operator=None):
        material = run["proposed"]
        if actions:
            material = [run["id"], self.artifacts.google.binding, actions, material]
        if disclosures:
            material = [run["id"], disclosures, material]
        if operator:
            material = [run["id"], operator, material]
        if run.get("plan_revision"):
            material = [run["id"], run["plan_revision"], material]
        return approval_hash(material)

    def _operator_action(self, target, payload):
        tool = target.partition(":")[0]
        if tool not in self.artifacts.operator_catalog():
            raise PermissionError("Operator tool unavailable")
        value = payload["input_1"]
        action = {"tool": tool, "input": value}
        if tool in BROWSER:
            browser = self.artifacts.browser
            action["input"] = browser.validate(value, tool)
            action["origins"] = sorted(browser.origins)
            action["credential_state_sha256"] = browser.state_fingerprint()
        elif tool in DESKTOP:
            action["input"] = self.artifacts.desktop.validate(value)
        elif tool == "managed-file":
            action["input"] = self.artifacts.managed.validate(value)
            action["scope"] = "managed/"
            if "input_2" in payload:
                folder = json.loads(payload["input_2"])
                if (action["input"]["action"] != "write-document" or
                        folder != {"directory": action["input"]["path"].rpartition("/")[0]}):
                    raise PlanValidationError("The verified folder must match the document destination")
        elif tool == "windows-application":
            action["input"] = self.artifacts.apps.validate(value)
            action["application_binding"] = self.artifacts.apps.binding(action["input"]["app"])
        elif tool == "extract-website":
            public_url(value)
        else:
            action["destination"] = "https://api.search.brave.com/res/v1/web/search"
        return action

    def _operator_preview(self, run):
        return {target: self._operator_action(target, payload) for target, payload in run["proposed"].items()
                if target.partition(":")[0] in OPERATOR_TOOLS}

    def _disclosures(self, run):
        return {step["target"]: {"task": step["id"], "model": self.artifacts.synthesis.name
                                 if self.artifacts.synthesis else None, "objective": run.get("goal", ""),
                                 "destination": getattr(self.artifacts.synthesis, "disclosure_destination", None),
                                 "sources": step["bindings"], "input_digest": approval_hash(recipe),
                                 "max_attempts": SYNTHESIS_ATTEMPT_LIMIT}
                for step in run["steps"] if step["app"] == "ai-synthesize"
                and (recipe := run["proposed"].get(step["target"])) is not None}

    def approve_digest(self, run_id: str, digest: str, *, authorize_google: bool = False,
                       authorize_content: bool = False, authorize_send: bool = False,
                       authorize_operator: bool = False, authorize_submission: bool = False) -> dict:
        run = self._load(run_id)
        actions = self.remote_preview(run)
        disclosures = self._disclosures(run)
        operator = self._operator_preview(run)
        if actions:
            if authorize_google is not True or not self.artifacts.google.connected:
                raise PermissionError("Review and explicitly approve the connected actions")
            if not authorize_send and any(t.startswith("send-gmail-draft:") for t in actions):
                raise PermissionError("Email sending requires a separate explicit approval")
        if disclosures and (authorize_content is not True or not self.artifacts.synthesis):
            raise PermissionError("Explicit hosted-content consent required")
        if operator and authorize_operator is not True:
            raise PermissionError("Explicit approval required for web, browser or desktop actions")
        if (any(action["tool"] in BROWSER and "request" in action["input"] for action in operator.values())
                and authorize_submission is not True):
            raise PermissionError("Browser submission requires separate approval of the exact request")
        if self._stage_digest(run, actions, disclosures, operator) != digest:
            raise ValueError("Approval no longer matches the displayed stage")
        if disclosures:
            grants = run.setdefault("content_grants", {})
            grants.update(disclosures)
            self._save(run, "hosted-content-consent", tasks=[item["task"] for item in disclosures.values()])
        if operator:
            run.setdefault("operator_grants", {}).update(operator)
            self._save(run, "operator-action-consent")
        return super().approve(run_id, run["proposed"])

    def _claim(self, run, step, operation, payload):
        if step["app"] in OPERATOR_TOOLS:
            if run.get("operator_grants", {}).get(step["target"]) != self._operator_action(step["target"], payload):
                raise PermissionError("Operator approval is stale")
        if step["app"] == "ai-synthesize":
            grant = run.get("content_grants", {}).get(step["target"], {})
            if (not self.artifacts.synthesis or grant.get("model") != self.artifacts.synthesis.name
                    or grant.get("destination") != getattr(self.artifacts.synthesis, "disclosure_destination", None)
                    or grant.get("input_digest") != approval_hash(payload)
                    or grant.get("objective") != run.get("goal", "")):
                raise PermissionError("Hosted content consent is unavailable or stale")
            super()._claim(run, step, operation, payload)
            self.artifacts.synthesis_context = (operation, grant["objective"], grant.get("max_attempts", 1))
            return
        if step["app"] in REMOTE:
            if not self.artifacts.effects or not self.artifacts.google.connected:
                raise PermissionError("Reconnect the approved profile")
            # A mutation must see the same direct and transitive inputs the
            # user approved, even if another tool ran earlier in this pass.
            steps = {item["id"]: item for item in run["steps"]}
            seen = set()

            def recheck(item, recipe):
                for field, (origin, source_field) in item["bindings"].items():
                    if origin.startswith("drive:"):
                        obs = self._observe(run, origin)
                        if obs is None or obs.fields.get(source_field) != recipe[field]:
                            raise PermissionError("Source changed before external dispatch")
                    else:
                        parent = steps[origin]
                        approved = run["approved"][parent["target"]]
                        if origin not in seen:
                            recheck(parent, approved)
                            seen.add(origin)
                        obs = self._observe(run, parent["target"])
                        if (obs is None or obs.operation != f'{run["id"]}/{origin}'
                                or obs.fields != approved or obs.result != recipe[field]):
                            raise PermissionError("Dependency changed before external dispatch")
            recheck(step, payload)
            if run["remaining"] < 5:
                raise ValueError("Insufficient budget for Google preflight, dispatch and verification")
            for role in ("sheet-tab-check", "calendar-owner-check", "target-empty-check"):
                self._charge(run, "verification", role)
        super()._claim(run, step, operation, payload)

    def _certified_fields(self, observed: ArtifactObservation, fresh: Fields, authorized: Fields) -> Fields:
        # A derived file result depends on every input to its transform. The
        # inherited executor still revalidates each selected source field.
        return {"result": observed.result} if fresh == authorized else {}

    def download(self, run_id: str, task: str) -> tuple[str, bytes]:
        run = self._load(run_id)
        step = next((item for item in run["steps"] if item["id"] == task), None)
        if not step or step["status"] != "verified" or step["app"] in REMOTE:
            raise ValueError("Unknown verified artifact")
        return self.artifacts.download(step["target"], f"{run_id}/{task}")

    def _public_artifact(self, step: dict, record: dict) -> dict:
        fields = record["approved"][step["target"]]
        artifact = {"task": step["id"], "kind": "file",
                    "download": f'/api/artifact/{record["id"]}/{step["id"]}'}
        if step["app"] == "managed-file":
            recipe = self.artifacts.managed.validate(fields["input_1"]) if self.artifacts.managed else json.loads(fields["input_1"])
            if recipe["action"] == "write-document":
                return {**artifact, "path": "managed/" + recipe["path"]}
            if recipe["action"] == "mkdir":
                return {**artifact, "kind": "folder", "path": "managed/" + recipe["path"]}
            artifact["kind"] = "receipt"
        path = self.artifacts.artifact_path(step["target"], fields)
        return {**artifact, "path": path.relative_to(self.artifacts.root).as_posix()}

    def _goal_checks(self, record: dict) -> list[str]:
        from io import BytesIO

        goal = record.get("goal", "")
        phrases, sections = required_text(goal)
        page = requires_one_page(goal)
        if not record["steps"] or any(
                step["status"] != "verified" for step in record["steps"]):
            return []
        checked_pdfs, text, headings, issues = [], [], set(), []
        steps = {step["id"]: step for step in record["steps"]}
        for step in steps.values():
            inputs = [origin for name, (origin, _) in step["bindings"].items() if name.startswith("input_")]
            if (requires_synthesis(goal, step["app"]) and any(not source.startswith("drive:plan-") for source in inputs)
                    and not all(steps.get(source, {}).get("app") == "ai-synthesize" for source in inputs)):
                issues.append("An authored deliverable lacks a verified synthesis dependency. Review its content.")
        if not (page or phrases or sections):
            return issues
        for step in record["steps"]:
            if step["app"] not in NAMED_OUTPUTS | {"managed-file"}:
                continue
            name, raw = self.download(record["id"], step["id"])
            suffix = Path(name).suffix
            if page and suffix == ".pdf":
                from pypdf import PdfReader

                checked_pdfs.append(len(PdfReader(BytesIO(raw)).pages))
            if phrases:
                text.append(extract_document(raw, suffix) if suffix in FORMATS else raw.decode("utf-8"))
            if sections and suffix == ".docx":
                from docx import Document

                headings.update(p.text for p in Document(BytesIO(raw)).paragraphs
                                if p.style.name.startswith("Heading "))
            if sections and suffix == ".pptx":
                from pptx import Presentation

                headings.update(slide.shapes.title.text for slide in Presentation(BytesIO(raw)).slides
                                if slide.shapes.title is not None)
            if sections and suffix in {".txt", ".md"}:
                headings.update(re.findall(r"^#{1,6}\s+(.+)$", raw.decode("utf-8"), re.M))
        if page and checked_pdfs != [1]:
            issues.append("The requested one-page PDF could not be confirmed.")
        normalized = [" ".join(item.split()) for item in text]
        if any(not any(" ".join(phrase.split()) in item for item in normalized) for phrase in phrases):
            issues.append("The exact text requested in the objective is missing.")
        if set(sections) - headings:
            issues.append("A heading or section explicitly requested in the objective is missing.")
        return issues

    def public_details(self, record: dict) -> dict:
        actions = self.remote_preview(record)
        disclosures = self._disclosures(record)
        operator = self._operator_preview(record)
        failures = self.artifacts.retrieval_failures(record["id"])
        try:
            goal_issues = self._goal_checks(record)
        except (OSError, ValueError):
            goal_issues = ["The requested deliverables could not be independently checked."]
        return {
            "unsupported": record["unsupported"],
            "external_actions": actions,
            "content_disclosures": list(disclosures.values()),
            "operator_actions": operator,
            "retrieval_failures": failures,
            "goal_checks": goal_issues,
            "semantic_review_required": any(step["app"] == "ai-synthesize" or
                                            requires_synthesis(record.get("goal", ""), step["app"])
                                            for step in record["steps"]),
            "approval_digest": self._stage_digest(record, actions, disclosures, operator) if record["steps"] else None,
            "artifacts": [
                self._public_artifact(step, record)
                for step in record["steps"] if step["status"] == "verified" and step["app"] not in REMOTE
            ],
            "writes": [
            {"task": step["id"], "title": payload["label"], "tool": step["app"],
                 **({"google_action": actions[step["target"]]} if step["app"] in REMOTE else
                    {"path": self.artifacts.artifact_path(step["target"], payload).relative_to(self.artifacts.root).as_posix()}),
                 "input_references": step["bindings"],
                 **({"draft": payload["input_1"]} if step["app"] in NAMED_OUTPUTS and
                    step["bindings"].get("input_1", [""])[0].startswith("drive:plan-") else {}),
                 "source_file_sha256": {field: value for field, value in payload.items()
                                        if field.startswith("provenance_")},
                 "input_sha256": {field: sha256(encode(value).encode()).hexdigest()
                                  for field, value in payload.items() if field.startswith("input_")}}
                for step in record["steps"] if (payload := record["proposed"].get(step["target"])) is not None
            ],
        }
