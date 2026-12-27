from backend.product.local_tools import TOOLS, content_valid


def test_checklist_retains_completion_and_avoids_repeated_markers():
    source = ["# Review\n- [ ] Check records\n* [x] Validate totals\n- Sign off\nNotify owner"]
    result = TOOLS["write-checklist"].render("Audit", source)
    assert result.splitlines()[2:] == [
        "- [ ] Check records", "- [x] Validate totals", "- [ ] Sign off", "- [ ] Notify owner"]
    assert content_valid("write-checklist", result, source)
    assert not content_valid("write-checklist", result.replace("[x]", "[ ]"), source)
    assert content_valid("write-checklist", "# Audit\n\n- [ ] - [ ] Check records\n", ["- [ ] Check records"])
