/**
 * Hecos Presenter — Shared State & Constants
 */
(function() {
    'use strict';

    const COMMENT_TYPES = new Set([
        'user_comment',
        'ai_comment',
        'message_exchange',
        'persona_switched',
        'new_chat',
        'coach_advice',
        'coach_evaluation',
        'search_commentary'
    ]);

    const VALID_MODES = new Set(['off', 'notifications', 'comments', 'both']);

    function isCommentType(type) {
        return COMMENT_TYPES.has(String(type || '').trim());
    }

    function isAllowedByMode(type, mode) {
        const m = VALID_MODES.has(mode) ? mode : 'notifications';
        if (m === 'off') return false;
        const t = String(type || 'system_info').trim();
        if (t === 'test') return true;
        if (m === 'both') return true;
        const isComm = isCommentType(t);
        if (m === 'comments') return isComm;
        if (m === 'notifications') return !isComm;
        return true;
    }

    function resolveModeFromConfig(cfg, isNetSearch) {
        if (!cfg || cfg.enabled === false) return 'off';
        const explicit = isNetSearch ? cfg.search_mode : cfg.chat_mode;
        if (explicit && VALID_MODES.has(explicit)) return explicit;
        const notif = isNetSearch
            ? (cfg.search_notifications_enabled !== false)
            : (cfg.notifications_enabled !== false);
        const comm = isNetSearch
            ? Boolean(cfg.commentary_on_search)
            : Boolean(cfg.commentary_on_messages);
        if (notif && comm) return 'both';
        if (notif) return 'notifications';
        if (comm) return 'comments';
        return 'off';
    }

    let savedFeedStyle = 'console';
    try {
        const s = localStorage.getItem('hecos_presenter_feed_style');
        if (s === 'console' || s === 'cards') savedFeedStyle = s;
    } catch (_) {}

    let savedTokenStyle = 'terminal';
    try {
        const ts = localStorage.getItem('hecos_presenter_token_style');
        if (ts === 'terminal' || ts === 'subtle' || ts === 'chips') savedTokenStyle = ts;
    } catch (_) {}

    window.HBSPresenterState = {
        displayMode: 'collapsed',
        feedStyle: savedFeedStyle, // 'console' | 'cards'
        tokenStyle: savedTokenStyle, // 'terminal' | 'subtle' | 'chips'
        presenterEnabled: true,
        contextActive: true,
        mode: 'notifications', // 'off' | 'notifications' | 'comments' | 'both'
        lastActiveMode: 'notifications',
        detachMode: 'docked',  // 'docked' | 'floating' | 'popout'
        hideTimeout: null,
        feedHistory: [],
        seenEntryIds: new Set(),
        MAX_FEED: 50,
        presenterHiddenTypes: new Set(),
        presenterSearchQuery: '',
        sessionFeeds: {},
        sessionBooted: {},
        currentSessionId: null,
        appBooted: false,

        COMMENT_TYPES: COMMENT_TYPES,
        isCommentType: isCommentType,
        isAllowedByMode: isAllowedByMode,
        resolveModeFromConfig: resolveModeFromConfig,

        TYPE_META: {
            system_info:       { icon: 'fas fa-info-circle',          color: '#6cb4ee', badge: 'SYS',      label: 'System Info',      tooltip: 'System Information' },
            system_status:     { icon: 'fas fa-circle',               color: '#4caf50', badge: 'STATUS',   label: 'Service Status',   iconSize: '9px', tooltip: 'System Status' },
            system_warning:    { icon: 'fas fa-exclamation-triangle', color: '#ffa726', badge: 'WARN',     label: 'System Warning',   tooltip: 'System Warning' },
            action_confirm:    { icon: 'fas fa-check-circle',         color: '#66bb6a', badge: 'OK',       label: 'Action Confirmed', tooltip: 'Action Confirmed' },
            tip:               { icon: 'fas fa-lightbulb',            color: '#ffd54f', badge: 'TIP',      label: 'Helpful Tip',      tooltip: 'Helpful Tip' },
            tip_of_day:        { icon: 'fas fa-lightbulb',            color: '#fbbf24', badge: 'TIP·DAY',  label: 'Tip of the Day',   tooltip: 'Official Tip of the Day' },
            module_guide:      { icon: 'fas fa-book-open',            color: '#34d399', badge: 'GUIDE',    label: 'Module Guide',     tooltip: 'Official Module Quick Guide' },
            package_event:     { icon: 'fas fa-box-open',             color: '#ab47bc', badge: 'PKG',      label: 'Package Event',    tooltip: 'Package Event' },
            log_important:     { icon: 'fas fa-clipboard-list',       color: '#ef5350', badge: 'LOG',      label: 'Important Log',    tooltip: 'Important Log' },
            persona_switched:  { icon: 'fas fa-user-astronaut',       color: '#e040fb', badge: 'AI·SOUL',  label: 'Soul Switched',    tooltip: 'Soul Switched' },
            new_chat:          { icon: 'fas fa-comments',             color: '#29b6f6', badge: 'AI·CHAT',  label: 'New Chat Session', tooltip: 'New Chat Session' },
            user_comment:      { icon: 'fas fa-user',                 color: '#42a5f5', badge: 'AI·USR',   label: 'User Commentary',  tooltip: "Comment on User's Message" },
            ai_comment:        { icon: 'fas fa-robot',                color: '#ab47bc', badge: 'AI',       label: 'AI Commentary',    tooltip: "Comment on AI's Response" },
            message_exchange:  { icon: 'fas fa-exchange-alt',         color: '#78909c', badge: 'AI·EXCH',  label: 'Dialogue Exchange',tooltip: 'Comment on Chat Exchange' },
            test:              { icon: 'fas fa-flask',                color: '#26c6da', badge: 'TEST',     label: 'Diagnostic Test',  tooltip: 'Test Event' },
            briefing:          { icon: 'fas fa-satellite-dish',       color: '#ff7043', badge: 'BRIEF',    label: 'System Briefing',  tooltip: 'System Briefing' },
            playbook_event:    { icon: 'fas fa-book-open',            color: '#a78bfa', badge: 'PLAYBOOK', label: 'Playbook Event',   tooltip: 'Playbook Event' },
            playbook_violation:{ icon: 'fas fa-ban',                  color: '#ef4444', badge: 'RULE',     label: 'Rule Violation',   tooltip: 'Playbook Rule Violation' },
            coach_advice:      { icon: 'fas fa-chalkboard-teacher',   color: '#f59e0b', badge: 'COACH',    label: 'Coach Suggestion', tooltip: 'Coach Suggestion' },
            coach_evaluation:  { icon: 'fas fa-clipboard-check',      color: '#14b8a6', badge: 'EVAL',     label: 'Coach Evaluation', tooltip: 'Coach Evaluation' },
            progress_milestone:{ icon: 'fas fa-tasks',                color: '#38bdf8', badge: 'TASK',     label: 'System Operation', tooltip: 'System Operation' },
            search_milestone:  { icon: 'fas fa-search',               color: '#38bdf8', badge: 'SEARCH',   label: 'Search Milestone', tooltip: 'Search Milestone' },
            search_commentary: { icon: 'fas fa-comment-dots',         color: '#c084fc', badge: 'AI·SRCH',  label: 'Search Commentary',tooltip: 'Search Commentary' },
            default:           { icon: 'fas fa-tower-broadcast',      color: '#ff512f', badge: 'EVENT',    label: 'Notification',     tooltip: 'Notification' }
        }
    };
})();
