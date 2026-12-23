"""
TREXY SELF - Module Loader
Dynamically loads feature modules so the core stays clean.
"""

import importlib
import pkgutil
from pathlib import Path
from typing import List
from loguru import logger

from config import BASE_DIR


def load_modules(package_name: str = "modules") -> List[str]:
    """
    Discover and import all modules under the given package.
    Each module can register its commands / panels on import.
    """
    loaded = []
    package_path = BASE_DIR / package_name

    if not package_path.exists():
        logger.warning(f"Modules path not found: {package_path}")
        return loaded

    for module_info in pkgutil.walk_packages(
        path=[str(package_path)],
        prefix=f"{package_name}.",
    ):
        try:
            importlib.import_module(module_info.name)
            loaded.append(module_info.name)
            logger.debug(f"Loaded module: {module_info.name}")
        except Exception as e:
            logger.error(f"Failed to load module {module_info.name}: {e}")

    logger.info(f"Loaded {len(loaded)} modules")
    return loaded


def load_panels() -> List[str]:
    """Load all panel modules."""
    return load_modules("panels")
