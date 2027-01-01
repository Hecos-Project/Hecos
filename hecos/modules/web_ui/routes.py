"""
MODULE: Web UI Routes Faculty
DESCRIPTION: Main routing facade for the Hecos WebUI Plugin.
             Sub-routes have been split into:
             - routes_config.py
             - routes_audio.py
             - routes_media.py
             - routes_system.py
"""

from .routes_config import init_config_routes
from .routes_audio import init_audio_routes
from .routes_media import init_media_routes
from .routes_system import init_system_routes
from .routes_security import init_security_routes
from .routes_keys import init_keys_routes
from .routes_packages import init_package_routes
from .routes_shortcuts import init_shortcuts_routes
from .routes_progress import init_progress_routes
from .routes_workspace_runner import init_workspace_runner_routes
from .action_plans import init_action_plans_routes
from .routes_copilot import init_copilot_routes

def init_routes(app, cfg_mgr, root_dir, logger, get_sm=None):
    """Initializes all component routes for the Web UI."""
    init_config_routes(app, cfg_mgr, root_dir, logger, get_sm)
    init_audio_routes(app, cfg_mgr, root_dir, logger, get_sm)
    init_media_routes(app, cfg_mgr, root_dir, logger, get_sm)
    init_system_routes(app, cfg_mgr, root_dir, logger, get_sm)
    from .routes_users import init_users_routes
    init_users_routes(app, logger)
    init_security_routes(app, logger)
    init_keys_routes(app, logger)
    init_shortcuts_routes(app, root_dir, logger)
    init_progress_routes(app, logger)
    init_workspace_runner_routes(app, cfg_mgr, logger)
    init_action_plans_routes(app, cfg_mgr, logger)
    init_copilot_routes(app, logger)
    

    # Hecos Package Manager (HPM)
    try:
        init_package_routes(app, root_dir, cfg_mgr, logger)
    except Exception as e:
        logger.warning(f"[WebUI] HPM routes failed to register: {e}")
