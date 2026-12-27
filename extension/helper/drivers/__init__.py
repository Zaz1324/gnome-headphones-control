# SPDX-License-Identifier: AGPL-3.0-or-later
"""All drivers. Fast Pair is the catch-all for brands without one."""
import re

from .airpods import AirPods
from .bose import Bose
from .earfun import EarFun
from .fastpair import FastPair
from .galaxy import Galaxy
from .huawei import Huawei
from .moondrop import Moondrop
from .nothing import Nothing
from .oppo import Oppo
from .redmi import Redmi
from .sony import Sony
from .soundcore import Soundcore

BRANDS = [Redmi, AirPods, Galaxy, Sony, Soundcore, Nothing, Huawei, Oppo, Bose, EarFun, Moondrop]


def candidates(name, uuids):
    """Drivers worth trying, best guess first."""
    fitting = [d for d in BRANDS if d.matches(name, uuids)]
    fitting.sort(key=lambda d: not re.search(d.names, name, re.I))      # a name says more than a service
    return fitting + [FastPair]
