/**
 * Hecos WebUI - Persona Avatar Management
 */

async function loadPersonaAvatar(personaName) {
    const preview = document.getElementById('ia-avatar-preview');
    if (!preview || !personaName) return;

    const name = personaName.replace('.yaml', '');
    try {
        const r = await fetch(`/api/persona/avatar?persona=${encodeURIComponent(name)}`);
        const d = await r.json();
        if (d.ok && d.avatar_path) {
            preview.src = d.avatar_path + '?t=' + Date.now();
        }
    } catch (e) {
        console.warn("[Avatar] Failed to load avatar for", name, e);
    }
    
    // Auto-refresh the Soul Media Library if the function is available
    if (typeof pmLoadMedia === 'function') {
        pmLoadMedia();
    }
    // Auto-refresh the Soul YAML Inspector if loaded
    if (window.SoulYamlInspector && typeof window.SoulYamlInspector.load === 'function') {
        window.SoulYamlInspector.load(name, true);
    }
}

async function uploadAvatar() {
    const input = document.getElementById('ia-avatar-input');
    const preview = document.getElementById('ia-avatar-preview');
    const loader = document.getElementById('ia-avatar-loading');
    const select = document.getElementById('ia-personality-main');
    
    if (!input.files || !input.files[0]) return;
    if (!select.value) {
        const _lang = (document.documentElement.lang || 'en').toLowerCase();
        alert(_lang.startsWith('it') ? "Seleziona prima un'Anima!" : _lang.startsWith('es') ? "¡Selecciona primero un Alma!" : "Select a Soul first!");
        return;
    }

    const file = input.files[0];
    const persona = select.value.replace('.yaml', '');

    // Show preview immediately using FileReader
    const reader = new FileReader();
    reader.onload = (e) => { preview.src = e.target.result; };
    reader.readAsDataURL(file);

    // Prepare upload
    const formData = new FormData();
    formData.append('file', file);
    formData.append('persona', persona);

    if (loader) loader.style.display = 'flex';
    
    try {
        const res = await fetch('/api/persona/avatar/upload', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();
        
        if (data.ok) {
            console.log("Avatar uploaded successfully:", data.avatar_path);
            // Refresh the preview with the server-side URL to confirm it's saved
            preview.src = data.avatar_path + '?t=' + Date.now();
        } else {
            alert("Errore caricamento: " + data.error);
        }
    } catch (e) {
        console.error("Upload error:", e);
        alert("Errore di rete durante il caricamento.");
    } finally {
        if (loader) loader.style.display = 'none';
        input.value = ''; // Reset input
    }
}

const _IA_AVATAR_SIZES = new Set(['small', 'medium', 'large']);

function applyPersonaAvatarPreviewSize(size) {
    const wrapper = document.getElementById('ia-avatar-wrapper');
    if (!wrapper) return;
    const normalized = _IA_AVATAR_SIZES.has(String(size || '').toLowerCase())
        ? String(size).toLowerCase()
        : 'medium';
    wrapper.classList.remove('ia-avatar-size-small', 'ia-avatar-size-medium', 'ia-avatar-size-large');
    wrapper.classList.add('ia-avatar-size-' + normalized);
}

// On page load and on persona selection change, load the correct avatar
document.addEventListener('DOMContentLoaded', () => {
    const sizeSelect = document.getElementById('ia-avatar-size');
    if (sizeSelect) {
        applyPersonaAvatarPreviewSize(sizeSelect.value);
    }

    const select = document.getElementById('ia-personality-main');
    if (!select) return;
    
    // Load avatar for the currently selected persona on page load
    // Use a short delay to ensure the select value is populated first by config_mapper
    setTimeout(() => {
        if (select.value) {
            loadPersonaAvatar(select.value);
        }
    }, 500);

    // Update avatar preview when user changes the persona dropdown
    select.addEventListener('change', () => {
        if (select.value) {
            loadPersonaAvatar(select.value);
        }
    });
});

function _escapeHtmlText(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function openPersonaAvatarPreview() {
    const vid = document.getElementById('ia-avatar-preview-vid');
    const img = document.getElementById('ia-avatar-preview');
    const isVideo = !!(vid && vid.style.display !== 'none' && vid.getAttribute('src'));
    const url = isVideo ? (vid.currentSrc || vid.src) : (img ? (img.currentSrc || img.src) : '');
    if (!url) return;

    const select = document.getElementById('ia-personality-main');
    const rawName = (select && select.value ? select.value : 'Avatar')
        .replace(/\.yaml$/i, '')
        .replace(/_/g, ' ');
    const type = isVideo ? 'video' : 'image';

    if (window.HecosGallery && typeof window.HecosGallery.open === 'function') {
        const hasFolderFn = typeof pmOpenFolder === 'function' && select && !!select.value;
        window.HecosGallery.open(
            [{ name: rawName, url, type }],
            0,
            {
                title: `<i class="fas fa-user-circle"></i> ${_escapeHtmlText(rawName)}`,
                hideFolder: !hasFolderFn,
                onOpenFolder: hasFolderFn ? () => pmOpenFolder() : null
            }
        );
    }
}

// Delegated listener so live preview resizing works even when #tab-ia is lazy-loaded
document.addEventListener('change', (e) => {
    if (e.target && e.target.id === 'ia-avatar-size') {
        applyPersonaAvatarPreviewSize(e.target.value);
    }
});

// Double-click avatar preview to enlarge in HecosGallery (ESC closes)
document.addEventListener('dblclick', (e) => {
    if (e.target && e.target.closest && e.target.closest('#ia-avatar-wrapper')) {
        e.preventDefault();
        openPersonaAvatarPreview();
    }
});

// Sync immediately if the panel DOM is already present when Phase 2 loads this script
(function syncInitialAvatarSize() {
    const sizeSelect = document.getElementById('ia-avatar-size');
    if (sizeSelect) applyPersonaAvatarPreviewSize(sizeSelect.value);
})();

window.uploadAvatar = uploadAvatar;
window.loadPersonaAvatar = loadPersonaAvatar;
window.applyPersonaAvatarPreviewSize = applyPersonaAvatarPreviewSize;
window.openPersonaAvatarPreview = openPersonaAvatarPreview;
