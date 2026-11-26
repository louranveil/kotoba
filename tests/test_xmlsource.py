import re
import unittest
import xml.etree.ElementTree as ET

from kotoba.build import xmlsource
from kotoba.build.xmlsource import SourceFormatError
from support import TemporaryDirectoryTestCase

CREATED = re.compile(r"<!--\s*Sample created:\s*(\d{4}-\d{2}-\d{2})\s*-->")

SAMPLE = """<?xml version="1.0"?>
<!DOCTYPE Sample [
<!ENTITY surname "family or surname">
<!ENTITY place "place name">
]>
<!-- Sample created: 2026-11-26 -->
<Sample>
<entry><id>1</id><kind>&surname;</kind><kind>&place;</kind><kind> sin entidad </kind><kind></kind></entry>
<entry><id>2</id></entry>
</Sample>
"""


class HeaderTest(TemporaryDirectoryTestCase):
    def write(self, text: str):
        path = self.directory / "sample.xml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_reads_the_date_and_the_entities_of_any_root(self):
        header = xmlsource.read_header(self.write(SAMPLE), "Sample", CREATED, SourceFormatError)
        self.assertEqual(header.created, "2026-11-26")
        self.assertEqual(header.tags, {"surname": "family or surname", "place": "place name"})

    def test_missing_date_is_none(self):
        text = SAMPLE.replace("<!-- Sample created: 2026-11-26 -->", "")
        header = xmlsource.read_header(self.write(text), "Sample", CREATED, SourceFormatError)
        self.assertIsNone(header.created)

    def test_missing_root_raises_the_given_error(self):
        class OtherError(SourceFormatError):
            pass

        with self.assertRaisesRegex(OtherError, "elemento raíz <Missing>"):
            xmlsource.read_header(self.write(SAMPLE), "Missing", CREATED, OtherError)


class ElementsTest(TemporaryDirectoryTestCase):
    def test_produces_each_element_in_file_order(self):
        path = self.directory / "sample.xml"
        path.write_text(SAMPLE, encoding="utf-8")
        ids = [element.findtext("id") for element in xmlsource.iter_elements(path, "entry", SourceFormatError)]
        self.assertEqual(ids, ["1", "2"])

    def test_broken_xml_raises_the_given_error(self):
        path = self.directory / "broken.xml"
        path.write_text("<Sample><entry><id>1</id>", encoding="utf-8")
        with self.assertRaisesRegex(SourceFormatError, "XML no válido"):
            list(xmlsource.iter_elements(path, "entry", SourceFormatError))


class HelpersTest(unittest.TestCase):
    def test_texts_skips_empty_children_and_strips_spaces(self):
        element = ET.fromstring("<e><kind> uno </kind><kind></kind><kind>  </kind><kind>dos</kind></e>")
        self.assertEqual(xmlsource.texts(element, "kind"), ["uno", "dos"])

    def test_codes_replaces_known_descriptions_only(self):
        element = ET.fromstring("<e><kind>family or surname</kind><kind>otra cosa</kind></e>")
        self.assertEqual(
            xmlsource.codes(element, "kind", {"family or surname": "surname"}), ("surname", "otra cosa")
        )


if __name__ == "__main__":
    unittest.main()
