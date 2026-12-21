/**
 * config_core_hub_tooltips.js
 * Central Hub Floating Module Tooltips (delegates rendering to global HecosTooltip).
 */

(function initHubTooltipEngine() {
    let _bound = false;

    function _cleanDescription(raw) {
        if (!raw) return '';
        const paragraphs = String(raw).split(/\r?\n\s*\r?\n/);
        let text = '';
        for (const p of paragraphs) {
            const trimmed = p.trim();
            if (trimmed) { text = trimmed; break; }
        }
        text = text
            .replace(/\r?\n/g, ' ')
            .replace(/^\s{0,3}#{1,6}\s+/g, '')
            .replace(/\*\*([^*]+)\*\*/g, '$1')
            .replace(/__([^_]+)__/g, '$1')
            .replace(/`([^`]+)`/g, '$1')
            .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
            .replace(/\s+/g, ' ')
            .trim();
        const MAX_LEN = 200;
        if (text.length > MAX_LEN) {
            const cut = text.slice(0, MAX_LEN - 1);
            const lastSp = cut.lastIndexOf(' ');
            text = (lastSp > 120 ? cut.slice(0, lastSp) : cut).replace(/[.,;:\s]+$/, '') + '…';
        }
        return text;
    }

    function _resolveModuleDescription(m) {
        if (!m) return '';
        const t = window._hubT || ((_, fb) => fb);
        let desc = '';
        if (m.descKey) desc = t(m.descKey, '');
        if (!desc) desc = m.description || m.desc || '';
        return _cleanDescription(desc);
    }

    function _resolveModuleTypePill(m) {
        const t = window._hubT || ((_, fb) => fb);
        let type = (m.moduleType || '').toLowerCase().trim();
        if (m.isCore) type = 'core_module';
        if (!type && m.isHpm) type = 'plugin';
        const meta = (window.HPM_TYPE_META && (window.HPM_TYPE_META[type] || window.HPM_TYPE_META.other))
            || { shortLabel: 'Module', color: '#6c8cff' };
        const baseLabel = t(meta.shortLabel, meta.shortLabel || 'Module');
        const ver = (!m.isCore && m.version) ? ` · v${String(m.version).replace(/^v/i, '')}` : '';
        return {
            text: `${baseLabel}${ver}`,
            color: meta.color || '#6c8cff',
        };
    }

    function _showForAnchor(anchorEl) {
        if (!window.HecosTooltip || !anchorEl || !document.body.contains(anchorEl)) return;
        const modId = anchorEl.getAttribute('data-mod-id');
        const modules = (window.CONFIG_HUB && window.CONFIG_HUB.modules) || [];
        const m = modules.find(item => item && item.id === modId);
        if (!m) return;

        const desc = _resolveModuleDescription(m);
        if (!desc) {
            window.HecosTooltip.hide(true);
            return;
        }
        const title = window.t ? window.t(m.label) : m.label;
        const iconHtml = window.getIconForModule ? window.getIconForModule(m.id, m.label, m.icon) : (m.icon || '');
        const pill = _resolveModuleTypePill(m);
        window.HecosTooltip.showRich(anchorEl, {
            title,
            iconHtml,
            badge: pill.text,
            badgeColor: pill.color,
            body: desc,
        });
    }

    function _findAnchor(target) {
        if (!target || typeof target.closest !== 'function') return null;
        return target.closest('#config-wall .module-card[data-mod-id], #config-tabs-bar button.tab[data-mod-id]');
    }

    window.initHubModuleTooltips = function() {
        if (_bound) return;
        _bound = true;

        document.addEventListener('mouseover', (e) => {
            const anchor = _findAnchor(e.target);
            if (!anchor || !window.HecosTooltip) return;
            window.HecosTooltip.schedule(anchor, () => _showForAnchor(anchor), 220);
        }, true);

        document.addEventListener('mouseout', (e) => {
            const anchor = _findAnchor(e.target);
            if (!anchor || !window.HecosTooltip) return;
            if (e.relatedTarget && anchor.contains(e.relatedTarget)) return;
            window.HecosTooltip.hide(false);
        }, true);

        document.addEventListener('focusin', (e) => {
            const anchor = _findAnchor(e.target);
            if (!anchor || !window.HecosTooltip) return;
            window.HecosTooltip.schedule(anchor, () => _showForAnchor(anchor), 120);
        }, true);

        document.addEventListener('focusout', (e) => {
            const anchor = _findAnchor(e.target);
            if (!anchor || !window.HecosTooltip) return;
            window.HecosTooltip.hide(true);
        }, true);
    };

    window.hideHubModuleTooltip = () => { if (window.HecosTooltip) window.HecosTooltip.hide(true); };
    window._hubCleanDescription = _cleanDescription;
    window._hubResolveModuleDescription = _resolveModuleDescription;
})();
