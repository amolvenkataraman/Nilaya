from django.test import SimpleTestCase

from nilaya.sdk.text import html_to_text, plain


class TextTests(SimpleTestCase):
    def test_plain_keeps_what_was_typed(self):
        self.assertEqual(plain(" Tom & Jerry <3\r\nnext\x07 "), "Tom & Jerry <3\nnext")
        self.assertEqual(plain(None), "")
        self.assertEqual(plain("abcdef", 3), "abc")

    def test_html_becomes_readable_text(self):
        self.assertEqual(html_to_text('<p>Join <a href="https://m.example/x">here</a> &amp; bring &lt;notes&gt;</p>'
                                      "<ul><li>one</li><li>two</li></ul><script>alert(1)</script>"),
                         "Join here (https://m.example/x) & bring <notes>\n\n• one\n• two")
        self.assertEqual(html_to_text('See <a href="https://x.org">https://x.org</a>'), "See https://x.org")
        self.assertEqual(html_to_text("2 < 3, no tags"), "2 < 3, no tags")  # plain text passes through
        self.assertEqual(html_to_text("a &amp;lt; b"), "a &lt; b")  # decoded once, not twice
