from .packing import Packing
from .toybench import Toybench

ADAPTERS = {cls.name: cls for cls in (Packing, Toybench)}
