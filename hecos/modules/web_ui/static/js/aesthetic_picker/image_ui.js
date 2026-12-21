class HecosAestheticImagePicker {
    static render(instance, wrapper) {
        const row = document.createElement('div');
        row.style.display = 'flex';
        row.style.flexDirection = 'column';
        row.style.gap = '8px';

        const topArea = document.createElement('div');
        topArea.style.display = 'flex';
        topArea.style.alignItems = 'center';
        topArea.style.justifyContent = 'space-between';

        const label = document.createElement('div');
        label.innerHTML = `<div style="font-size: 13px; font-weight: 600; color: var(--text); display:flex; align-items:center; gap:6px;">
                            <i class="fas fa-image" style="color:var(--accent);"></i> ${instance.options.imageLabel}
                           </div>`;

        const resetBtn = document.createElement('button');
        resetBtn.type = 'button';
        resetBtn.className = 'btn-reset-mini';
        resetBtn.title = window.t ? window.t('Reset Image') : 'Reset Image';
        resetBtn.innerHTML = '<i class="fas fa-undo"></i>';
        resetBtn.addEventListener('click', () => instance.options.onReset(instance));

        topArea.appendChild(label);
        topArea.appendChild(resetBtn);

        const btnGroup = document.createElement('div');
        btnGroup.style.display = 'flex';
        btnGroup.style.alignItems = 'center';
        btnGroup.style.gap = '8px';

        const nativePickerBtn = document.createElement('button');
        nativePickerBtn.type = 'button';
        nativePickerBtn.className = 'btn btn-sm btn-secondary';
        nativePickerBtn.innerHTML = '<i class="fas fa-folder-open"></i> ' + (window.t ? window.t('Choose File') : 'Choose File');
        
        const clearBtn = document.createElement('button');
        clearBtn.type = 'button';
        clearBtn.className = 'btn btn-sm btn-danger';
        clearBtn.innerHTML = '<i class="fas fa-trash"></i> ' + (window.t ? window.t('Remove') : 'Remove');
        clearBtn.style.display = instance.currentImage ? 'inline-block' : 'none';

        const pathPreview = document.createElement('div');
        pathPreview.style.fontSize = '11px';
        pathPreview.style.color = 'var(--muted)';
        pathPreview.style.wordBreak = 'break-all';
        pathPreview.innerText = instance.currentImage ? instance.currentImage.split(/[\\/]/).pop() : (window.t ? window.t('No image') : 'No image');

        nativePickerBtn.addEventListener('click', async () => {
            nativePickerBtn.disabled = true;
            const originalHtml = nativePickerBtn.innerHTML;
            nativePickerBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> ' + (window.t ? window.t('Wait...') : 'Wait...');
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), 90000);
            try {
                const resp = await fetch('/api/system/explorer/pick-native', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        mode: 'open',
                        title: window.t ? window.t('Select Background Image') : 'Select Background Image',
                        filetypes: [
                            ['Image Files', '*.jpg *.jpeg *.png *.gif *.webp *.bmp'],
                            ['All Files', '*.*']
                        ]
                    }),
                    signal: controller.signal
                });
                const data = await resp.json();
                if (data.ok && data.path) {
                    instance.currentImage = data.path;
                    pathPreview.innerText = data.path.split(/[\\/]/).pop();
                    clearBtn.style.display = 'inline-block';
                    instance.options.onImageChange(instance.currentImage);
                } else if (!data.ok && data.error) {
                    if (window.toast) window.toast('error', data.error);
                    console.warn('HecosAestheticPicker: pick-native failed', data.error);
                }
            } catch (e) {
                console.error("HecosAestheticPicker: OS Pick error", e);
                if (window.toast) {
                    window.toast('warning', e.name === 'AbortError'
                        ? 'File dialog timed out — check if it opened behind the browser or use the Web Browser button.'
                        : 'Could not open native file dialog.');
                }
            } finally {
                clearTimeout(timer);
                nativePickerBtn.disabled = false;
                nativePickerBtn.innerHTML = originalHtml;
            }
        });

        const webPickerBtn = document.createElement('button');
        webPickerBtn.type = 'button';
        webPickerBtn.className = 'btn btn-sm btn-secondary';
        webPickerBtn.title = 'Browse local files inside the browser UI';
        webPickerBtn.innerHTML = '<i class="fas fa-images"></i> ' + (window.t ? window.t('Browse') : 'Browse');
        webPickerBtn.style.display = window.HecosFilePicker ? 'inline-block' : 'none';
        webPickerBtn.addEventListener('click', () => {
            if (!window.HecosFilePicker) return;
            window.HecosFilePicker.open({
                title: window.t ? window.t('Select Background Image') : 'Select Background Image',
                mode: 'file',
                onSelect: (chosenPath) => {
                    if (!chosenPath) return;
                    instance.currentImage = chosenPath;
                    pathPreview.innerText = chosenPath.split(/[\\/]/).pop();
                    clearBtn.style.display = 'inline-block';
                    instance.options.onImageChange(instance.currentImage);
                }
            });
        });

        clearBtn.addEventListener('click', () => {
            instance.currentImage = '';
            pathPreview.innerText = window.t ? window.t('No image') : 'No image';
            clearBtn.style.display = 'none';
            instance.options.onClearImage();
        });

        btnGroup.appendChild(nativePickerBtn);
        btnGroup.appendChild(webPickerBtn);
        btnGroup.appendChild(clearBtn);
        
        row.appendChild(topArea);
        row.appendChild(btnGroup);
        row.appendChild(pathPreview);
        
        wrapper.appendChild(row);
    }
}
window.HecosAestheticImagePicker = HecosAestheticImagePicker;
