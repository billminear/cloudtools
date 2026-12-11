"""Tests for labs/midterm.py, with the shared tests in exam_cases.py."""

import unittest

from exam_cases import ExamTests  # first: it sets the import path

from labs import midterm


class MidtermTest(ExamTests, unittest.TestCase):
    exam = midterm


if __name__ == "__main__":
    unittest.main()
