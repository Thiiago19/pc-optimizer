"""Ponto de entrada usado pelo Nuitka para gerar PCOptimizer.exe."""

from pc_optimizer.core.settings import mark_frozen
from pc_optimizer.main import main

mark_frozen()
raise SystemExit(main())
