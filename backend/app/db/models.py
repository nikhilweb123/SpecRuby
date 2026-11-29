"""Import every module's models here so Base.metadata is complete for Alembic."""

from app.db.base import Base
from app.modules.analysis import models as _analysis  # noqa: F401
from app.modules.assemblies import models as _assemblies  # noqa: F401
from app.modules.audit import models as _audit  # noqa: F401
from app.modules.benchmarks import models as _benchmarks  # noqa: F401
from app.modules.costing import models as _costing  # noqa: F401
from app.modules.documents import models as _documents  # noqa: F401
from app.modules.engineering import models as _engineering  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.quotations import models as _quotations  # noqa: F401
from app.modules.rfqs import models as _rfqs  # noqa: F401
from app.modules.subscriptions import models as _subscriptions  # noqa: F401

__all__ = ["Base"]
