/* CampusRank Py — 2-Warning Proctoring Engine (Locks on 3rd Violation) + Camera/Mic */
(function () {
  'use strict';
  window.pyToast = (msg, type = 'ok') => {
    let box = document.querySelector('.toast-box');
    if (!box) { box = document.createElement('div'); box.className = 'toast-box'; document.body.appendChild(box); }
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 3500);
  };

  class PyProctor {
    constructor(cfg) {
      this.attemptId = cfg.attemptId;
      this.exam = cfg.exam;
      this.getDraft = cfg.getDraft || (() => null);
      this.onUpdate = cfg.onUpdate || (() => {});
      this.onLocked = cfg.onLocked || (() => {});
      this.active = false;
      this.terminating = false;
      this.lastAt = 0;
      this.startedAt = Date.now();
      this.camStatus = 'OFF';
      this.micStatus = 'OFF';
      this.stream = null;
      this.audioCtx = null;
      this.raf = null;
      this.loudSince = 0;
      this.lastNoiseAt = 0;
      this.pip = null;
    }

    start() {
      if (!this.exam.proctoring_enabled || this.active) return;
      this.active = true;
      this.startedAt = Date.now();
      this.checkScreenShare();

      document.addEventListener('visibilitychange', () => {
        if (this.active && !this.terminating && document.hidden) {
          this.report('TAB_SWITCH', 'Switched browser tab or minimized exam window.');
        }
      });
      window.addEventListener('blur', () => {
        if (!this.active || this.terminating || Date.now() - this.startedAt < 1200) return;
        setTimeout(() => {
          if (this.active && !this.terminating && !document.hasFocus()) {
            this.report(document.hidden ? 'TAB_SWITCH' : 'WINDOW_BLUR', 'Exam window lost focus.');
          }
        }, 180);
      });
      if (this.exam.require_fullscreen) {
        document.addEventListener('fullscreenchange', () => {
          if (this.active && !this.terminating && !document.fullscreenElement) {
            this.report('FULLSCREEN_EXIT', 'Exited mandatory fullscreen mode.');
          }
        });
        this.promptFullscreen();
      }
      if (this.exam.block_copy_paste || true) {
        ['copy', 'cut', 'paste', 'contextmenu'].forEach((ev) => {
          document.addEventListener(ev, (e) => {
            if (!this.active || this.terminating) return;
            e.preventDefault();
            window.pyToast(`${ev} is disabled during this exam.`, 'warn');
          }, true);
        });
      }
      window.addEventListener('pagehide', () => {
        if (!this.active || this.terminating) return;
        try {
          const payload = JSON.stringify({ type: 'TAB_SWITCH', details: 'Page unloaded during exam.', draft: this.getDraft() });
          navigator.sendBeacon(`/api/attempts/${this.attemptId}/violation`, new Blob([payload], { type: 'application/json' }));
        } catch {}
      });
      window.addEventListener('beforeunload', (e) => {
        if (this.active && !this.terminating) {
          e.preventDefault();
          e.returnValue = '';
        }
      });
      document.addEventListener('keydown', (e) => {
        if (!this.active || this.terminating) return;
        const k = e.key.toLowerCase();
        if (
          e.key === 'F11' || e.key === 'F12' ||
          (e.ctrlKey && ['w', 't', 'n', 'u', 'tab'].includes(k)) ||
          (e.ctrlKey && e.shiftKey && ['i', 'j', 'c'].includes(k))
        ) {
          e.preventDefault();
          e.stopPropagation();
          window.pyToast('Shortcut disabled during proctored exam.', 'warn');
        }
      }, true);
    }

    async checkScreenShare() {
      try {
        const devices = navigator.mediaDevices?.enumerateDevices ? await navigator.mediaDevices.enumerateDevices() : [];
        const suspicious = devices.some((d) => /screen|display|capture|virtual|obs|anydesk|teamviewer/i.test(d.label || ''));
        const extended = window.screen && window.screen.isExtended === true;
        if (suspicious || extended) {
          const gate = document.createElement('div');
          gate.id = 'py-screenshare-gate';
          gate.innerHTML = `
            <div class="proctor-overlay" style="z-index:10001;">
              <div class="proctor-card" style="max-width:480px;">
                <h2>🚫 Screen Sharing / External Display Detected</h2>
                <p style="margin:8px 0 18px;">Active screen sharing, virtual capture, or an extended display was detected. Stop screen sharing and disconnect external displays to start the test.</p>
                <button class="btn btn-primary" onclick="location.reload()" style="width:100%;justify-content:center;">Re-Check &amp; Start Test</button>
              </div>
            </div>`;
          document.body.appendChild(gate);
          this.terminating = true;
        }
      } catch {}
    }

    async promptFullscreen() {
      if (!this.exam.require_fullscreen || document.fullscreenElement) return;
      try {
        await document.documentElement.requestFullscreen();
        if (document.fullscreenElement) return;
      } catch {}
      if (document.getElementById('py-fs-gate')) return;
      const gate = document.createElement('div');
      gate.id = 'py-fs-gate';
      gate.innerHTML = `
        <div class="proctor-overlay" style="z-index:10000;">
          <div class="proctor-card warn" style="max-width:460px;">
            <h2>🖥️ Fullscreen Required</h2>
            <p style="margin:8px 0 18px;">This proctored exam must run in fullscreen mode. Click below to enter fullscreen and begin.</p>
            <button class="btn btn-primary" id="py-fs-enter-btn" style="width:100%;justify-content:center;">Enter Fullscreen &amp; Continue</button>
          </div>
        </div>`;
      document.body.appendChild(gate);
      document.getElementById('py-fs-enter-btn').addEventListener('click', async () => {
        try {
          await document.documentElement.requestFullscreen();
          this.startedAt = Date.now();
          gate.remove();
        } catch {
          window.pyToast('Please allow fullscreen in your browser to continue.', 'warn');
        }
      });
    }

    async enableAV({ camera = true, mic = true } = {}) {
      if (!camera && !mic) return;
      if (!navigator.mediaDevices?.getUserMedia) {
        this.camStatus = camera ? 'ERROR' : 'OFF';
        this.micStatus = mic ? 'ERROR' : 'OFF';
        return;
      }
      try {
        this.stream = await navigator.mediaDevices.getUserMedia({ video: camera ? { width: 320, height: 240 } : false, audio: mic });
        const vt = this.stream.getVideoTracks();
        const at = this.stream.getAudioTracks();
        this.camStatus = vt.length ? 'ON' : (camera ? 'DENIED' : 'OFF');
        this.micStatus = at.length ? 'ON' : (mic ? 'DENIED' : 'OFF');
        vt.forEach((t) => t.addEventListener('ended', () => { if (this.active && !this.terminating) { this.camStatus = 'OFF'; this.report('CAMERA_DISABLED', 'Webcam stopped mid-exam.'); } }));
        at.forEach((t) => t.addEventListener('ended', () => { if (this.active && !this.terminating) { this.micStatus = 'OFF'; this.report('MIC_DISABLED', 'Microphone stopped mid-exam.'); } }));

        const pip = document.createElement('div');
        pip.className = 'av-pip';
        pip.innerHTML = `${camera ? '<video autoplay playsinline muted></video>' : ''}${mic ? '<div style="padding:5px 8px;font-size:10px;color:#34d399;font-weight:700;">🎤 MIC LIVE<div class="mic-track"><div class="mic-fill" id="py-mic-fill"></div></div></div>' : ''}`;
        if (camera && vt.length) pip.querySelector('video').srcObject = new MediaStream(vt);
        document.body.appendChild(pip);
        this.pip = pip;

        if (mic && at.length && (window.AudioContext || window.webkitAudioContext)) {
          this.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
          const src = this.audioCtx.createMediaStreamSource(new MediaStream(at));
          const an = this.audioCtx.createAnalyser();
          an.fftSize = 256;
          src.connect(an);
          const buf = new Uint8Array(an.frequencyBinCount);
          const tick = () => {
            if (!this.active) return;
            an.getByteTimeDomainData(buf);
            let s = 0;
            for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; s += v * v; }
            const pct = Math.min(100, Math.round(Math.sqrt(s / buf.length) * 380));
            const f = document.getElementById('py-mic-fill');
            if (f) { f.style.width = `${pct}%`; f.style.background = pct > 60 ? '#ef4444' : '#10b981'; }
            if (pct > 55) {
              if (!this.loudSince) this.loudSince = Date.now();
              if (Date.now() - this.loudSince > 2400 && Date.now() - this.lastNoiseAt > 15000) {
                this.lastNoiseAt = Date.now();
                window.pyToast('Sustained audio/speech detected!', 'warn');
                fetch(`/api/attempts/${this.attemptId}/violation`, {
                  method: 'POST', headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ type: 'MIC_NOISE_ALERT', details: 'Sustained background speech/noise detected.' }),
                }).catch(() => {});
              }
            } else { this.loudSince = 0; }
            this.raf = requestAnimationFrame(tick);
          };
          this.raf = requestAnimationFrame(tick);
        }
      } catch {
        if (camera) this.camStatus = 'DENIED';
        if (mic) this.micStatus = 'DENIED';
        window.pyToast('Camera/Mic access denied.', 'warn');
      }
    }

    async report(type, details) {
      if (!this.active || this.terminating || Date.now() - this.lastAt < 1400) return;
      this.lastAt = Date.now();
      try {
        const res = await fetch(`/api/attempts/${this.attemptId}/violation`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ type, details, draft: this.getDraft() }),
        });
        const data = await res.json();
        if (data.terminated || data.locked) {
          this.terminating = true;
          this.stop();
          this.showOverlay(true, type, details, data.violation_count, data.max_violations);
          this.onLocked();
        } else if (data.counted) {
          this.onUpdate(data);
          this.showOverlay(false, type, details, data.violation_count, data.max_violations);
        }
      } catch {}
    }

    showOverlay(locked, type, details, count, max) {
      let ov = document.getElementById('py-proctor-ov');
      if (!ov) { ov = document.createElement('div'); ov.id = 'py-proctor-ov'; document.body.appendChild(ov); }
      const rem = Math.max(0, max - count - 1);
      ov.innerHTML = `
        <div class="proctor-overlay">
          <div class="proctor-card ${locked ? '' : 'warn'}">
            <h2 style="margin-top:0;">${locked ? '⛔ Exam Locked & Auto-Submitted' : `⚠ Warning ${count} of ${max - 1}`}</h2>
            <p style="color:#475569;line-height:1.6;">
              <strong>${type.replace(/_/g, ' ')}</strong>: ${details}<br/>
              ${locked ? 'Violation limit reached. Saved drafts are queued for grading.' : `You have <strong>${rem} warning${rem === 1 ? '' : 's'} remaining</strong> before your exam is locked.`}
            </p>
            <button class="btn ${locked ? 'btn-danger' : 'btn-primary'}" id="ov-act-btn">
              ${locked ? 'View Final Summary' : 'Re-Enter Fullscreen & Continue'}
            </button>
          </div>
        </div>
      `;
      document.getElementById('ov-act-btn').addEventListener('click', async () => {
        if (locked) {
          if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
          window.location.reload();
        } else {
          if (this.exam.require_fullscreen && !document.fullscreenElement) {
            try { await document.documentElement.requestFullscreen(); } catch {}
          }
          ov.innerHTML = '';
        }
      });
    }

    stop() {
      this.active = false;
      if (this.raf) cancelAnimationFrame(this.raf);
      if (this.audioCtx) this.audioCtx.close().catch(() => {});
      if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
      if (this.pip) this.pip.remove();
    }
  }
  window.PyProctor = PyProctor;
})();
