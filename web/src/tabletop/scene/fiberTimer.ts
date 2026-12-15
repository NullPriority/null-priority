import { Timer } from "three";

// Fiber 9 drives its frame loop via getDelta() and writes elapsedTime
// directly for manually advanced frames. Timer uses an explicit update.
export class FiberTimer {
  private readonly timer = new Timer();
  autoStart = true;
  running = false;
  elapsedTime = 0;
  startTime = 0;
  oldTime = 0;

  start() {
    this.timer.reset();
    this.startTime = this.oldTime = performance.now();
    this.elapsedTime = 0;
    this.running = true;
  }

  stop() {
    this.getDelta();
    this.running = this.autoStart = false;
  }

  getDelta() {
    if (!this.running) {
      if (this.autoStart) this.start();
      return 0;
    }
    this.timer.update();
    const delta = this.timer.getDelta();
    this.oldTime += delta * 1000;
    this.elapsedTime += delta;
    return delta;
  }

  getElapsedTime() {
    this.getDelta();
    return this.elapsedTime;
  }
}
