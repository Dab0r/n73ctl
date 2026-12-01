"""x-obex/folder-listing parser tests (no phone required)."""

import unittest

from n73ctl.errors import ListingError
from n73ctl.listing import parse

# A real N73 response (C:/Data), including the DOCTYPE and internal subset.
N73_LISTING = b"""<?xml version="1.0"?>
<!DOCTYPE folder-listing SYSTEM "obex-folder-listing.dtd"
  [ <!ATTLIST folder mem-type CDATA #IMPLIED>
  <!ATTLIST folder label CDATA #IMPLIED> ]>
<folder-listing version="1.0">
   <parent-folder />
   <folder name="Documents" modified="20060119T020730Z" user-perm="RWD" mem-type="DEV"/>
   <folder name="Installs" modified="20070122T000018Z" user-perm="RWD" mem-type="DEV"/>
   <file name="test.txt" size="5433" modified="20471231T210000Z" user-perm="RWD"/>
</folder-listing>"""


class ListingTests(unittest.TestCase):
    def test_parses_n73_listing(self):
        entries = parse(N73_LISTING)
        self.assertEqual([e.name for e in entries], ["Documents", "Installs", "test.txt"])

        docs, installs, test = entries
        self.assertTrue(docs.is_dir)
        self.assertIsNone(docs.size)
        self.assertEqual(docs.mem_type, "DEV")
        self.assertEqual(docs.modified.year, 2006)

        self.assertFalse(test.is_dir)
        self.assertEqual(test.size, 5433)
        self.assertEqual(test.user_perm, "RWD")

    def test_volume_label(self):
        data = (b'<?xml version="1.0"?><folder-listing version="1.0">'
                b'<folder name="C:" user-perm="RW" mem-type="DEV" '
                b'label="\xd0\x9f\xd0\xb0\xd0\xbc\xd1\x8f\xd1\x82\xd1\x8c"/>'
                b"</folder-listing>")
        entry = parse(data)[0]
        self.assertEqual(entry.name, "C:")
        self.assertTrue(entry.is_dir)
        self.assertEqual(entry.label, "Память")

    def test_empty_answer_is_error(self):
        with self.assertRaises(ListingError):
            parse(b"")

    def test_broken_xml_is_error(self):
        with self.assertRaises(ListingError):
            parse(b"<folder-listing><file name='x'>")

    def test_wrong_root_is_error(self):
        with self.assertRaises(ListingError):
            parse(b"<wrong/>")


if __name__ == "__main__":
    unittest.main()
