window.native.onOverlayText((t) => { document.getElementById('text').textContent = 'AI is controlling: ' + t; });
for (const id of ['pause', 'stop']) document.getElementById(id).onclick = () => window.native.overlayControl(id);
