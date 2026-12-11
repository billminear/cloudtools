"""Tests for labs/practice.py, with the tests it shares with the other midterm check file."""

import unittest

from exam_cases import ExamTests  # first: it sets the import path

from labs import practice


class PracticeTest(ExamTests, unittest.TestCase):
    exam = practice


if __name__ == "__main__":
    unittest.main()
