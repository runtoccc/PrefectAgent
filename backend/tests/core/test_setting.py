from pathlib import Path
import sys
current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))
from core.config import get_settings
settings = get_settings()
print(settings.model_dump())
