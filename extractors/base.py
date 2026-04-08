from dataclasses import dataclass, field
from typing import Any, List, Optional


@dataclass
class BBox:
    x0: float
    y0: float
    x1: float
    y1: float
    page: int

    def to_dict(self):
        return {"x0": round(self.x0, 2), "y0": round(self.y0, 2),
                "x1": round(self.x1, 2), "y1": round(self.y1, 2), "page": self.page}


@dataclass
class CellConf:
    row: int
    col: int
    conf: float

    def to_dict(self):
        return {"row": self.row, "col": self.col, "confidence": round(self.conf, 4)}


@dataclass
class Table:
    table_id: int
    page_start: int
    page_end: int
    title: Optional[str]
    columns: List[str]
    rows: List[List[Any]]
    bbox: Optional[BBox] = None
    method: str = "unknown"
    accuracy: float = 1.0
    cell_confs: List[CellConf] = field(default_factory=list)
    continued_from: Optional[int] = None

    def to_dict(self):
        return {
            "table_id": self.table_id,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "title": self.title,
            "columns": self.columns,
            "rows": self.rows,
        }


@dataclass
class DocResult:
    doc_id: str
    tables: List[Table]

    def to_dict(self):
        return {"document_id": self.doc_id, "tables": [t.to_dict() for t in self.tables]}
