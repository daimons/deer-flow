"""Tests for document processing pipeline."""

import asyncio
from pathlib import Path

from deerflow.knowledge.processor import convert_file_to_text


def test_convert_txt_file(tmp_path):
    f = tmp_path / "test.txt"
    f.write_text("Hello from text file.")
    result = asyncio.run(convert_file_to_text(f))
    assert result == "Hello from text file."


def test_convert_csv_file(tmp_path):
    f = tmp_path / "data.csv"
    f.write_text("name,age\nAlice,30\nBob,25")
    result = asyncio.run(convert_file_to_text(f))
    assert "Alice" in result


def test_convert_md_file(tmp_path):
    f = tmp_path / "doc.md"
    f.write_text("# Title\n\nSome content.")
    result = asyncio.run(convert_file_to_text(f))
    assert "# Title" in result


def test_convert_code_file(tmp_path):
    f = tmp_path / "main.py"
    f.write_text("print('hello')")
    result = asyncio.run(convert_file_to_text(f))
    assert "print('hello')" in result
