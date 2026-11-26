"""Ayudas compartidas por las pruebas."""

import gzip
import shutil
import tempfile
import unittest
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
MINI_JMDICT = DATA_DIR / "mini_jmdict.xml"
MINI_JMNEDICT = DATA_DIR / "mini_jmnedict.xml"


class TemporaryDirectoryTestCase(unittest.TestCase):
    """Caso de prueba con un directorio temporal que se borra al terminar."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)

    def mini_jmdict_gz(self) -> Path:
        """Copia comprimida del miniatura de JMdict, como la que sirve EDRDG."""
        target = self.directory / "JMdict.gz"
        with open(MINI_JMDICT, "rb") as source, gzip.open(target, "wb") as destination:
            shutil.copyfileobj(source, destination)
        return target

    def mini_jmnedict_gz(self) -> Path:
        """Copia comprimida del miniatura de JMnedict, como la que sirve EDRDG."""
        target = self.directory / "JMnedict.xml.gz"
        with open(MINI_JMNEDICT, "rb") as source, gzip.open(target, "wb") as destination:
            shutil.copyfileobj(source, destination)
        return target
