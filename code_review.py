#!/usr/bin/env python3
"""
Automatic Code Review Script
Reviews all files in the project for syntax, semantic, and compilation issues.
"""

import os
import subprocess
import sys
from pathlib import Path
from datetime import datetime


# File type configurations with their review tools
FILE_CONFIGS = {
    "python": {
        "extensions": [".py"],
        "reviewers": [
            {
                "name": "Python Syntax Check",
                "command": ["python", "-m", "py_compile"],
                "check_type": "syntax"
            },
            {
                "name": "Type Check (mypy)",
                "command": ["mypy"],
                "check_type": "semantic"
            }
        ]
    },
    "markdown": {
        "extensions": [".md"],
        "reviewers": [
            {
                "name": "Markdown Lint",
                "command": ["markdownlint", "--stdin"] if sys.platform == "win32" else ["mdl"],
                "check_type": "format"
            }
        ]
    },
    "json": {
        "extensions": [".json"],
        "reviewers": [
            {
                "name": "JSON Parser",
                "command": ["python", "-c", "import json, sys; json.load(sys.stdin)"],
                "check_type": "syntax"
            }
        ]
    },
    "yaml": {
        "extensions": [".yaml", ".yml"],
        "reviewers": [
            {
                "name": "YAML Parser",
                "command": ["python", "-c", "import yaml, sys; yaml.safe_load(sys.stdin)"],
                "check_type": "syntax"
            }
        ]
    },
    "shell": {
        "extensions": [".sh", ".bat", ".cmd"],
        "reviewers": [
            {
                "name": "ShellCheck (Unix)",
                "command": ["shellcheck"],
                "check_type": "syntax"
            },
            {
                "name": "Powershell Syntax",
                "command": ["pwsh", "-Command", "Get-Command"],
                "check_type": "syntax"
            }
        ]
    },
    "git-hooks": {
        "extensions": [".sample"],
        "reviewers": [
            {
                "name": "Git Hook Syntax",
                "command": ["bash", "-n"],
                "check_type": "syntax"
            }
        ]
    }
}


def get_all_files(project_root):
    """Get all files in the project, excluding VCS and virtual environments."""
    files = []
    
    for root, dirs, filenames in os.walk(project_root):
        # Skip VCS and virtual environment directories
        dirs[:] = [d for d in dirs if d not in {'.git', '.venv', 'venv', '__pycache__', '.mypy_cache', 'node_modules'}]
        
        for filename in filenames:
            filepath = os.path.join(root, filename)
            files.append(filepath)
    
    return files


def get_file_extension(filepath):
    """Get file extension."""
    return Path(filepath).suffix.lower()


def find_reviewer(filepath, configs):
    """Find appropriate reviewers for a file."""
    ext = get_file_extension(filepath)
    
    for config in configs.values():
        if ext in config["extensions"]:
            return config["reviewers"], config["name"]
    
    return [], None


def run_reviewer(filepath, reviewer_command, project_root):
    """Run a reviewer command on a file."""
    try:
        # Handle different command formats
        if isinstance(reviewer_command, str):
            command = reviewer_command
        else:
            command = reviewer_command
        
        if isinstance(command, list):
            # Build command with file path
            full_command = command + [filepath]
            
            result = subprocess.run(
                full_command,
                cwd=project_root,
                capture_output=True,
                text=True,
                timeout=30
            )
            
            return {
                "success": result.returncode == 0,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode
            }
        else:
            # Pipe file content to command
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            result = subprocess.run(
                command,
                input=content,
                cwd=project_root,
                capture_output=True,
                text=True,
                timeout=30
            )
            
            return {
                "success": result.returncode == 0,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode
            }
            
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "stdout": "",
            "stderr": "Review timed out after 30 seconds",
            "returncode": -1
        }
    except FileNotFoundError:
        return {
            "success": False,
            "stdout": "",
            "stderr": f"Reviewer tool not found. Please install required tools.",
            "returncode": -1
        }
    except Exception as e:
        return {
            "success": False,
            "stdout": "",
            "stderr": str(e),
            "returncode": -1
        }


def review_file(filepath, project_root):
    """Review a single file."""
    results = []
    
    reviewers, file_type = find_reviewer(filepath, FILE_CONFIGS)
    
    if not reviewers:
        return [{
            "file": filepath,
            "skipped": True,
            "reason": f"No reviewers configured for file type ({get_file_extension(filepath)})"
        }]
    
    for reviewer in reviewers:
        result = run_reviewer(filepath, reviewer["command"], project_root)
        
        results.append({
            "file": filepath,
            "file_type": file_type,
            "reviewer": reviewer["name"],
            "check_type": reviewer.get("check_type", "unknown"),
            "success": result["success"],
            "stdout": result["stdout"].strip() if result["stdout"] else "",
            "stderr": result["stderr"].strip() if result["stderr"] else "",
            "returncode": result["returncode"]
        })
    
    return results


def generate_report(all_results, output_file="code_review_report.md"):
    """Generate a markdown report of all reviews."""
    report_lines = [
        "# Code Review Report",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## Summary",
        ""
    ]
    
    # Calculate summary
    total_files = len(all_results)
    skipped = sum(1 for r in all_results if r.get("skipped", False))
    passed = sum(1 for r in all_results if not r.get("skipped", False) and r.get("success", False))
    failed = sum(1 for r in all_results if not r.get("skipped", False) and not r.get("success", False))
    
    report_lines.extend([
        f"- **Total Files Reviewed**: {total_files}",
        f"- **Passed**: {passed}",
        f"- **Failed**: {failed}",
        f"- **Skipped**: {skipped}",
        ""
    ])
    
    if failed > 0:
        report_lines.extend([
            "## ❌ Failed Reviews",
            ""
        ])
        
        for result in all_results:
            if not result.get("skipped", False) and not result.get("success", False):
                report_lines.extend([
                    f"### {result['file']}",
                    f"- **Reviewer**: {result['reviewer']}",
                    f"- **Type**: {result['check_type']}",
                    f"- **Return Code**: {result['returncode']}",
                    "",
                    "```",
                    result.get("stderr", "No error output"),
                    "```",
                    ""
                ])
    
    if skipped > 0:
        report_lines.extend([
            "## ⏭️ Skipped Files",
            ""
        ])
        
        for result in all_results:
            if result.get("skipped", False):
                report_lines.extend([
                    f"- {result['file']}: {result.get('reason', 'Unknown')}"
                ])
    
    if passed > 0:
        report_lines.extend([
            "## ✅ Passed Reviews",
            ""
        ])
        
        passed_files = [r['file'] for r in all_results if not r.get("skipped", False) and r.get("success", False)]
        unique_passed = list(set(passed_files))
        for file in unique_passed:
            report_lines.append(f"- {file}")
    
    report_lines.extend([
        "",
        "## Detailed Results",
        ""
    ])
    
    for result in all_results:
        status = "✅" if result.get("success", False) else ("❌" if not result.get("skipped", False) else "⏭️")
        report_lines.extend([
            f"### {status} {result['file']}",
            f"- **File Type**: {result.get('file_type', 'N/A')}",
            f"- **Reviewer**: {result.get('reviewer', 'N/A')}",
            f"- **Status**: {'Passed' if result.get('success', False) else ('Failed' if not result.get('skipped', False) else 'Skipped')}",
            ""
        ])
    
    # Write report
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(report_lines))
    
    print(f"\nReport written to: {output_file}")
    return report_lines


def main():
    """Main function."""
    print("=== Automatic Code Review ===\n")
    
    # Get project root
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = script_dir
    
    # Get all files
    print("Scanning project files...")
    files = get_all_files(project_root)
    print(f"Found {len(files)} files\n")
    
    # Review each file
    all_results = []
    
    for filepath in files:
        print(f"Reviewing: {os.path.relpath(filepath, project_root)}")
        results = review_file(filepath, project_root)
        all_results.extend(results)
    
    # Generate report
    print("\nGenerating report...")
    report = generate_report(all_results)
    
    # Print summary
    print("\n" + "\n".join(report[:10]))
    
    # Print failures
    failures = [r for r in all_results if not r.get("skipped", False) and not r.get("success", False)]
    if failures:
        print("\n" + "=" * 50)
        print("FAILED REVIEWS:")
        for f in failures:
            print(f"\n{f['file']}: {f['reviewer']}")
            if f['stderr']:
                print(f"  {f['stderr'][:200]}...")
    
    print("\n" + "=" * 50)
    print("Code review complete!")
    
    return 0 if all(r.get("success", True) for r in all_results if not r.get("skipped", False)) else 1


if __name__ == "__main__":
    sys.exit(main())