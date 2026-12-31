"""Where matplotlib draws to on the Python page: into pictures that the page shows below the cell."""
import sys

from matplotlib.backend_bases import FigureManagerBase as FigureManager  # noqa: F401 - matplotlib asks for these names
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas  # noqa: F401


def show(*_args, **_kwargs):
    sys.modules["pandexai_room"].room.show_pictures()
