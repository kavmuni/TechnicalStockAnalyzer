#!/usr/bin/env python3
"""
Script to track code changes and update documentation when ~100 lines changed.
"""

import os
import hashlib


def get_git_diff_stats():
    """Get line statistics from git diff."""
    try:
        import subprocess
        result = subprocess.run(
            ["git", "diff", "--stat"],
            capture_output=True,
            text=True,
            cwd=os.path.dirname(os.path.abspath(__file__))
        )
        if result.returncode == 0:
            return result.stdout
    except Exception:
        pass
    return None


def count_lines_in_file(filepath):
    """Count lines in a file."""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return len(f.readlines())
    except Exception:
        return 0


def get_python_files():
    """Get list of Python files in project."""
    python_files = []
    for root, _, files in os.walk("."):
        if ".venv" in root or "__pycache__" in root or ".git" in root:
            continue
        for file in files:
            if file.endswith(".py"):
                python_files.append(os.path.join(root, file))
    return python_files


def get_total_lines():
    """Get total lines of Python code."""
    python_files = get_python_files()
    return sum(count_lines_in_file(f) for f in python_files)


def get_change_threshold(current_lines):
    """Get the nearest 100-line threshold."""
    return ((current_lines // 100) + 1) * 100


def should_update_docs(current_lines):
    """Check if we should update docs based on line count crossing a 100-line threshold."""
    threshold = get_change_threshold(current_lines)
    # Update when we're close to or have crossed a 100-line threshold (within 20 lines)
    return current_lines >= threshold - 20


def update_readme():
    """Update README.md with current project state."""
    readme_path = "README.md"
    
    python_files = get_python_files()
    total_lines = get_total_lines()
    
    readme_content = f"""# TechnicalStockAnalyzer
This is an Agentic app for the Technical Stock Analyzer

## Project Stats

- **Python Files**: {len(python_files)}
- **Total Lines of Code**: {total_lines}

## Development

This project uses Python and is set up with a virtual environment.
"""
    
    try:
        with open(readme_path, "w", encoding="utf-8") as f:
            f.write(readme_content)
        print(f"Updated {readme_path}")
        return True
    except Exception as e:
        print(f"Error updating {readme_path}: {e}")
        return False


def update_steering_docs():
    """Update steering documentation based on current project state."""
    python_files = get_python_files()
    total_lines = get_total_lines()
    
    # Update tech.md
    tech_content = f"""# Tech Stack

## Build System & Runtime

- **Language**: Python
- **IDE**: PyCharm (based on .idea/ directory)
- **Environment**: Virtual environment (venv/) supported per .gitignore

## Stack

- Python-based application (version not yet specified)
- No external dependencies documented yet (no requirements.txt, pyproject.toml, or setup.py)

## Project Stats

- **Total Python Files**: {len(python_files)}
- **Total Lines of Code**: {total_lines}

## Common Commands

| Command | Description |
|---------|-------------|
| `python main.py` | Run the application (once implemented) |
| `python -m pytest` | Run tests (once pytest is configured) |
| `python -m venv venv` | Create virtual environment |

## Notes

- Project is currently in initial setup phase
- No build/test commands defined yet as no source code exists
- Will use standard Python packaging tools once dependencies are added
"""
    
    try:
        with open(".kiro/steering/tech.md", "w", encoding="utf-8") as f:
            f.write(tech_content)
        print("Updated .kiro/steering/tech.md")
    except Exception as e:
        print(f"Error updating .kiro/steering/tech.md: {e}")
    
    # Update structure.md
    structure_content = f"""# Project Structure

```
TechnicalStockAnalyzer/
├── .git/              # Git repository
├── .kiro/             # Kiro configuration
│   └── steering/      # Steering documents (this folder)
├── __pycache__/       # Python bytecode (ignored by git)
├── venv/              # Virtual environment (ignored by git)
├── .gitignore         # Git ignore rules
├── LICENSE            # License file
├── update_docs.py     # Documentation update script
└── README.md          # Project README
```

## Current State

The project has {len(python_files)} Python file(s) with {total_lines} line(s) of code.

## Expected Structure (to be determined)

Once development begins, a typical Python project structure will likely include:

```
src/                 # Source code
tests/               # Test files
docs/                # Documentation
data/                # Data files (if applicable)
```
"""
    
    try:
        with open(".kiro/steering/structure.md", "w", encoding="utf-8") as f:
            f.write(structure_content)
        print("Updated .kiro/steering/structure.md")
    except Exception as e:
        print(f"Error updating .kiro/steering/structure.md: {e}")
    
    # Update product.md
    product_content = f"""# TechnicalStockAnalyzer

An Agentic application for Technical Stock Analysis.

## Current Status

This project is in active development.

## Stats

- **Python Files**: {len(python_files)}
- **Total Lines of Code**: {total_lines}
"""
    
    try:
        with open(".kiro/steering/product.md", "w", encoding="utf-8") as f:
            f.write(product_content)
        print("Updated .kiro/steering/product.md")
        return True
    except Exception as e:
        print(f"Error updating .kiro/steering/product.md: {e}")
        return False


def main():
    """Main function."""
    print("=== Code Change Tracker ===")
    
    python_files = get_python_files()
    total_lines = get_total_lines()
    
    print(f"Found {len(python_files)} Python files")
    print(f"Total lines of Python code: {total_lines}")
    
    threshold = get_change_threshold(total_lines)
    print(f"Next documentation update threshold: {threshold} lines")
    
    if should_update_docs(total_lines):
        print("\nThreshold reached - updating documentation!")
        updated = update_readme()
        updated = update_steering_docs() and updated
        if updated:
            print("\nDocumentation update complete!")
        else:
            print("\nSome documentation updates failed.")
    else:
        print(f"\nWaiting for ~100 lines. Currently at {total_lines} lines (next threshold: {threshold})")
    
    diff_stats = get_git_diff_stats()
    if diff_stats:
        print("\nRecent git changes:")
        print(diff_stats)


if __name__ == "__main__":
    main()