// Vision Hub Preset Toolbar & Cloud Policy (extracted from config_vision.html)
window._getVisionCloudPolicy = function () {
    const mode = document.getElementById('vision-bridge-mode')?.value || window.cfg?.vision?.bridge?.mode || 'auto';
    const btEl = document.getElementById('backend-type');
    const backendType = String(
        (btEl && btEl.value)
        || window.cfg?.backend?.active_model_source
        || window.cfg?.backend?.type
        || 'ollama'
    ).toLowerCase();
    const isLocalBackend = backendType !== 'cloud' && backendType !== 'hybrid';

    const allowCloudEl = document.getElementById('llm-allow-cloud');
    const globalAllowCloud = allowCloudEl
        ? Boolean(allowCloudEl.checked)
        : (window.cfg?.llm?.allow_cloud ?? true);

    const cloudToggleEl = document.getElementById('vision-bridge-cloud-enabled');
    const cloudEnabled = cloudToggleEl
        ? Boolean(cloudToggleEl.checked)
        : Boolean(window.cfg?.vision?.bridge?.cloud_enabled ?? false);

    const cloudModelVal = String(
        document.getElementById('vision-cloud-model')?.value
        || window.cfg?.vision?.bridge?.cloud_model
        || 'disabled'
    ).toLowerCase();
    const cloudModelDisabled = !cloudModelVal || cloudModelVal === 'disabled' || cloudModelVal === 'none' || cloudModelVal === 'off';

    const bridgeAllowsCloud = (mode === 'cloud') || (mode === 'auto' && !isLocalBackend);
    const cloudActive = Boolean(bridgeAllowsCloud && globalAllowCloud && cloudEnabled && !cloudModelDisabled);

    return {
        mode,
        backendType,
        isLocalBackend,
        globalAllowCloud,
        cloudEnabled,
        cloudModelDisabled,
        cloudActive,
    };
};

window._applyVisionModeVisibility = function (modeOverride) {
    const modeSel = document.getElementById('vision-bridge-mode');
    const mode = modeOverride || modeSel?.value || 'auto';
    const policy = window._getVisionCloudPolicy();
    policy.mode = mode;

    const cloudCard = document.getElementById('card-vision-cloud');
    const localCard = document.getElementById('card-vision-local');
    const promptCard = document.getElementById('card-vision-prompt');
    const offlineNotice = document.getElementById('vision-offline-notice');
    const offlineText = document.getElementById('vision-offline-notice-text');
    const cloudRow = document.getElementById('row-vision-cloud-enabled');
    const cloudSwitch = document.getElementById('vision-bridge-cloud-enabled');
    const cloudFallbackBadge = document.getElementById('vision-cloud-fallback-badge');
    const cloudCardBadge = document.getElementById('vision-cloud-card-badge');

    // Reset cloud opt-in row state first
    const showCloudOptInRow = (mode === 'auto' || mode === 'cloud');
    if (cloudRow) {
        cloudRow.style.display = showCloudOptInRow ? 'flex' : 'none';
        const lockedByLocalOrGlobal = (mode === 'auto' && policy.isLocalBackend) || !policy.globalAllowCloud;
        cloudRow.classList.toggle('vc-locked-row', lockedByLocalOrGlobal);
        cloudRow.classList.toggle('vc-row-dimmed', !lockedByLocalOrGlobal && !policy.cloudEnabled);
        if (cloudSwitch) cloudSwitch.disabled = lockedByLocalOrGlobal;
    }

    if (cloudFallbackBadge) {
        if (!policy.globalAllowCloud) {
            cloudFallbackBadge.className = 'vc-lock-status-pill is-inactive';
            cloudFallbackBadge.innerHTML = '<i class="fas fa-ban"></i> INACTIVE (CLOUD OFF)';
        } else if (mode === 'local_ollama' || mode === 'disabled' || mode === 'active_model') {
            cloudFallbackBadge.className = 'vc-lock-status-pill is-inactive';
            cloudFallbackBadge.innerHTML = '<i class="fas fa-ban"></i> INACTIVE';
        } else if (mode === 'auto' && policy.isLocalBackend) {
            cloudFallbackBadge.className = 'vc-lock-status-pill is-inactive';
            cloudFallbackBadge.innerHTML = '<i class="fas fa-shield-alt"></i> INACTIVE (LOCAL BACKEND)';
        } else if (!policy.cloudEnabled || policy.cloudModelDisabled) {
            cloudFallbackBadge.className = 'vc-lock-status-pill is-inactive';
            cloudFallbackBadge.innerHTML = '<i class="fas fa-ban"></i> INACTIVE';
        } else {
            cloudFallbackBadge.className = 'vc-lock-status-pill is-active';
            cloudFallbackBadge.innerHTML = '<i class="fas fa-cloud"></i> ACTIVE';
        }
    }

    if (mode === 'local_ollama') {
        if (cloudCard) cloudCard.style.display = 'none';
        if (localCard) localCard.style.display = 'block';
        if (promptCard) promptCard.style.display = 'block';
        if (offlineNotice) offlineNotice.style.display = 'flex';
        if (offlineText) offlineText.textContent = '100% Local & Offline Mode Active — Online and Cloud AI services are strictly excluded.';
    } else if (mode === 'cloud') {
        // Explicit Cloud Inspector selected: show card so user can see/configure it,
        // but keep it dimmed gray & clearly labeled INACTIVE unless Cloud Vision is unlocked & enabled.
        if (cloudCard) {
            cloudCard.style.display = 'block';
            cloudCard.classList.toggle('vc-cloud-inactive', !policy.cloudActive);
        }
        if (localCard) localCard.style.display = 'none';
        if (promptCard) promptCard.style.display = 'block';
        if (offlineNotice) offlineNotice.style.display = policy.cloudActive ? 'none' : 'flex';
        if (offlineText && !policy.cloudActive) {
            offlineText.textContent = 'Cloud Vision Inspector is INACTIVE — enable "Allow Cloud Vision Inspector / Fallback" and select a Cloud model to activate.';
        }
    } else if (mode === 'active_model') {
        if (cloudCard) cloudCard.style.display = 'none';
        if (localCard) localCard.style.display = 'none';
        if (promptCard) promptCard.style.display = 'block';
        if (offlineNotice) offlineNotice.style.display = policy.isLocalBackend ? 'flex' : 'none';
        if (offlineText && policy.isLocalBackend) {
            offlineText.textContent = 'Local Active Model Selected — Vision Bridge stays 100% local (Cloud Vision inactive).';
        }
    } else if (mode === 'disabled') {
        if (cloudCard) cloudCard.style.display = 'none';
        if (localCard) localCard.style.display = 'none';
        if (promptCard) promptCard.style.display = 'none';
        if (offlineNotice) offlineNotice.style.display = 'none';
    } else { // 'auto'
        // Hecos Privacy Policy: when a Local backend is selected OR Cloud Fallback is OFF,
        // Cloud Vision Inspector disappears completely instead of showing green Cloud/Vision Ready.
        const showCloudCardInAuto = !policy.isLocalBackend && policy.globalAllowCloud && policy.cloudEnabled;
        if (cloudCard) {
            cloudCard.style.display = showCloudCardInAuto ? 'block' : 'none';
            cloudCard.classList.toggle('vc-cloud-inactive', !policy.cloudActive);
        }
        if (localCard) localCard.style.display = 'block';
        if (promptCard) promptCard.style.display = 'block';
        if (offlineNotice) offlineNotice.style.display = showCloudCardInAuto ? 'none' : 'flex';
        if (offlineText && !showCloudCardInAuto) {
            offlineText.textContent = policy.isLocalBackend
                ? 'Local Backend Selected — Cloud Vision Inspector is hidden & inactive (Privacy Policy).'
                : 'Cloud Vision Fallback is Disabled — Running strictly local (Cloud Vision inactive).';
        }
    }

    if (cloudCardBadge) {
        cloudCardBadge.className = policy.cloudActive
            ? 'vc-lock-status-pill is-active'
            : 'vc-lock-status-pill is-inactive';
        cloudCardBadge.innerHTML = policy.cloudActive
            ? '<i class="fas fa-cloud"></i> ACTIVE'
            : '<i class="fas fa-ban"></i> INACTIVE';
    }

    if (typeof window._updateVisionModelBadge === 'function') {
        const cloudSel = document.getElementById('vision-cloud-model');
        if (cloudSel) window._updateVisionModelBadge(cloudSel, 'vision-cloud-model-status', 'cloud');
    }
};

(function bindVisionPrivacySync() {
    if (window._vcPrivacySyncBound) return;
    window._vcPrivacySyncBound = true;
    document.addEventListener('change', function (e) {
        const id = e?.target?.id;
        if (id === 'backend-type' || id === 'llm-allow-cloud') {
            if (typeof window._applyVisionModeVisibility === 'function') {
                window._applyVisionModeVisibility(document.getElementById('vision-bridge-mode')?.value || 'auto');
            }
        }
    });
})();
