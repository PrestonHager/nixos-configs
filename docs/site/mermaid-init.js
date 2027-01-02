// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.

(() => {
    const darkThemes = ['ayu', 'navy', 'coal'];
    const lightThemes = ['light', 'rust'];

    const classList = document.getElementsByTagName('html')[0].classList;

    let lastThemeWasLight = true;
    for (const cssClass of classList) {
        if (darkThemes.includes(cssClass)) {
            lastThemeWasLight = false;
            break;
        }
    }

    const theme = lastThemeWasLight ? 'default' : 'dark';
    mermaid.initialize({ startOnLoad: false, theme });

    // Lightbox state for maximizing any Mermaid diagram with pan + zoom.
    let modal = null;
    let stage = null;
    let canvas = null;
    let zoomLabel = null;
    let scale = 1;
    let tx = 0;
    let ty = 0;
    let baseW = 0;
    let baseH = 0;

    const applyTransform = () => {
        if (!canvas || !zoomLabel) return;
        canvas.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;
        zoomLabel.textContent = `${Math.round(scale * 100)}%`;
    };

    const fitToStage = () => {
        if (!stage || !baseW || !baseH) {
            scale = 1;
            tx = 0;
            ty = 0;
            applyTransform();
            return;
        }
        const availW = Math.max(stage.clientWidth - 48, 100);
        const availH = Math.max(stage.clientHeight - 48, 100);
        scale = Math.min(availW / baseW, availH / baseH, 3);
        tx = 0;
        ty = 0;
        applyTransform();
    };

    const zoomBy = (factor) => {
        scale = Math.min(Math.max(scale * factor, 0.15), 8);
        applyTransform();
    };

    const closeModal = () => {
        if (!modal) return;
        modal.hidden = true;
        document.body.classList.remove('mermaid-modal-open');
        if (canvas) canvas.textContent = '';
    };

    const ensureModal = () => {
        if (modal) return;
        modal = document.createElement('div');
        modal.className = 'mermaid-modal';
        modal.hidden = true;
        modal.setAttribute('role', 'dialog');
        modal.setAttribute('aria-modal', 'true');
        modal.setAttribute('aria-label', 'Maximized Mermaid diagram');

        const bar = document.createElement('div');
        bar.className = 'mermaid-modal-bar';

        const title = document.createElement('span');
        title.className = 'mermaid-modal-title';
        title.textContent = 'Diagram viewer';

        const actions = document.createElement('div');
        actions.className = 'mermaid-modal-actions';

        const mkBtn = (label, aria, onClick) => {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'mermaid-modal-btn';
            b.textContent = label;
            b.setAttribute('aria-label', aria);
            b.addEventListener('click', onClick);
            return b;
        };

        const zoomOut = mkBtn('−', 'Zoom out', () => zoomBy(0.8));
        zoomLabel = document.createElement('span');
        zoomLabel.className = 'mermaid-modal-zoom';
        zoomLabel.textContent = '100%';
        const zoomIn = mkBtn('+', 'Zoom in', () => zoomBy(1.25));
        const fitBtn = mkBtn('Fit', 'Fit diagram to screen', fitToStage);
        const closeBtn = mkBtn('Close ×', 'Close maximized diagram', closeModal);

        actions.append(zoomOut, zoomLabel, zoomIn, fitBtn, closeBtn);
        bar.append(title, actions);

        stage = document.createElement('div');
        stage.className = 'mermaid-modal-stage';
        canvas = document.createElement('div');
        canvas.className = 'mermaid-modal-canvas';
        stage.appendChild(canvas);

        // Close when clicking the empty backdrop around the SVG.
        stage.addEventListener('click', (e) => {
            if (e.target === stage) closeModal();
        });

        // Wheel zoom.
        stage.addEventListener('wheel', (e) => {
            e.preventDefault();
            zoomBy(e.deltaY < 0 ? 1.12 : 1 / 1.12);
        }, { passive: false });

        // Drag to pan.
        let dragging = false;
        let startX = 0;
        let startY = 0;
        let startTx = 0;
        let startTy = 0;

        stage.addEventListener('pointerdown', (e) => {
            if (e.button !== 0) return;
            dragging = true;
            startX = e.clientX;
            startY = e.clientY;
            startTx = tx;
            startTy = ty;
            stage.classList.add('dragging');
            stage.setPointerCapture(e.pointerId);
        });
        stage.addEventListener('pointermove', (e) => {
            if (!dragging) return;
            tx = startTx + (e.clientX - startX);
            ty = startTy + (e.clientY - startY);
            applyTransform();
        });
        const stopDrag = (e) => {
            if (!dragging) return;
            dragging = false;
            stage.classList.remove('dragging');
            try { stage.releasePointerCapture(e.pointerId); } catch (_) { /* ignore */ }
        };
        stage.addEventListener('pointerup', stopDrag);
        stage.addEventListener('pointercancel', stopDrag);

        modal.append(bar, stage);
        document.body.appendChild(modal);

        document.addEventListener('keydown', (e) => {
            if (modal.hidden) return;
            if (e.key === 'Escape') closeModal();
            else if (e.key === '+' || e.key === '=') zoomBy(1.25);
            else if (e.key === '-') zoomBy(0.8);
            else if (e.key === '0') fitToStage();
        });
        window.addEventListener('resize', () => {
            if (!modal.hidden) fitToStage();
        });
    };

    const openDiagram = (svg) => {
        ensureModal();
        const clone = svg.cloneNode(true);
        const vb = svg.viewBox && svg.viewBox.baseVal;
        const rect = svg.getBoundingClientRect();
        baseW = (vb && vb.width > 0) ? vb.width : rect.width;
        baseH = (vb && vb.height > 0) ? vb.height : rect.height;
        if (baseW > 0 && baseH > 0) {
            clone.setAttribute('width', String(baseW));
            clone.setAttribute('height', String(baseH));
            clone.style.width = `${baseW}px`;
            clone.style.height = `${baseH}px`;
        }
        clone.style.maxWidth = 'none';
        clone.style.maxHeight = 'none';

        canvas.textContent = '';
        canvas.appendChild(clone);
        modal.hidden = false;
        document.body.classList.add('mermaid-modal-open');
        requestAnimationFrame(fitToStage);
    };

    const attachMaximizeButtons = () => {
        document.querySelectorAll('.mermaid').forEach((container) => {
            if (container.closest('.mermaid-wrap')) return;
            const svg = container.querySelector('svg');
            if (!svg) return;

            const wrap = document.createElement('div');
            wrap.className = 'mermaid-wrap';
            container.parentNode.insertBefore(wrap, container);
            wrap.appendChild(container);

            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'mermaid-max-btn';
            btn.textContent = '⤢ Maximize';
            btn.setAttribute('aria-label', 'Maximize Mermaid chart');
            btn.addEventListener('click', () => openDiagram(svg));
            wrap.appendChild(btn);
        });
    };

    const runResult = mermaid.run();
    if (runResult && typeof runResult.then === 'function') {
        runResult.then(attachMaximizeButtons).catch(() => attachMaximizeButtons());
    } else {
        setTimeout(attachMaximizeButtons, 0);
    }

    // Simplest way to make mermaid re-render the diagrams in the new theme is via refreshing the page

    for (const darkTheme of darkThemes) {
        document.getElementById('mdbook-theme-' + darkTheme)?.addEventListener('click', () => {
            if (lastThemeWasLight) {
                window.location.reload();
            }
        });
    }

    for (const lightTheme of lightThemes) {
        document.getElementById('mdbook-theme-' + lightTheme)?.addEventListener('click', () => {
            if (!lastThemeWasLight) {
                window.location.reload();
            }
        });
    }
})();
