/* PCM microphone capture. The worklet sends samples and never produces audible output. */
class WorkspaceRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.left = sampleRate * 30;
    this.buffer = new Int16Array(1024);
    this.used = 0;
    this.port.onmessage = ({data}) => { if (data === "flush") this.flush(); };
  }

  flush() {
    if (this.used) this.port.postMessage(this.buffer.slice(0, this.used));
    this.used = 0;
  }

  process(inputs) {
    for (const value of inputs[0]?.[0] ?? []) {
      if (!this.left) break;
      this.left -= 1;
      this.buffer[this.used++] = Math.max(-32768, Math.min(32767, value * 32768));
      if (this.used === this.buffer.length || !this.left) this.flush();
    }
    return true;
  }
}
registerProcessor("workspace-recorder", WorkspaceRecorder);
