"""Base común de las bases de datos de Kotoba, de solo lectura.

Cualquier base construida por `kotoba build` (palabras, nombres, kanji) tiene una tabla `meta` con su
procedencia: versión del esquema, fuente, fecha del fichero de EDRDG, hash, idiomas y atribución. Esta
clase abre la base, comprueba que es de Kotoba y de un esquema compatible, y responde a las preguntas que
no dependen del contenido: de dónde vienen los datos y cuánto tiempo hace de ellos.
"""

import sqlite3
from datetime import date
from pathlib import Path

# La licencia de EDRDG exige actualizar los datos con regularidad; un servidor debe hacerlo al menos
# una vez al mes. Pasado este plazo, los adaptadores avisan de que conviene ejecutar `kotoba build --refresh`.
STALE_AFTER_DAYS = 30


class DatabaseError(Exception):
    """La base de datos no existe, no es de Kotoba o tiene un esquema incompatible."""


class SourceDatabase:
    """Conexión de solo lectura a una base de Kotoba, con su procedencia."""

    default_source_key = "jmdict"
    """Fuente que se supone cuando la base no tiene la fila `source` (las bases de palabras antiguas)."""

    def __init__(self, path: Path, schema_version: int):
        path = Path(path)
        if not path.is_file():
            raise DatabaseError(f"no se encuentra la base de datos: {path} (ejecuta antes `kotoba build`)")
        self._connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            self._meta = dict(self._connection.execute("SELECT key, value FROM meta"))
        except sqlite3.DatabaseError as error:
            self._connection.close()
            raise DatabaseError(f"{path} no es una base de datos de Kotoba ({error})") from error
        version = self._meta.get("schema_version")
        if version != str(schema_version):
            self._connection.close()
            raise DatabaseError(
                f"{path} tiene la versión de esquema {version} y este Kotoba espera la {schema_version};"
                " reconstrúyela con `kotoba build`"
            )

    def close(self) -> None:
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    @property
    def meta(self) -> dict[str, str]:
        """Procedencia de los datos: fechas, hash del fichero fuente, idiomas y atribución."""
        return dict(self._meta)

    @property
    def source_key(self) -> str:
        """Fuente de la base: `jmdict` (palabras), `jmnedict` (nombres propios), `kanjidic2` (kanji)."""
        return self._meta.get("source", self.default_source_key)

    def source_age_days(self, today: date | None = None) -> int | None:
        """Días desde la fecha de generación del fichero fuente, o None si la base no la registra."""
        created = self._meta.get(f"{self.source_key}_created")
        if not created:
            return None
        try:
            created_date = date.fromisoformat(created)
        except ValueError:
            return None
        # EDRDG fecha sus ficheros en UTC: en zonas horarias por detrás de UTC la fecha puede ser de "mañana".
        return max(0, ((today or date.today()) - created_date).days)

    def is_stale(self, today: date | None = None) -> bool:
        """Indica si los datos tienen más de `STALE_AFTER_DAYS` días."""
        age = self.source_age_days(today)
        return age is not None and age > STALE_AFTER_DAYS
