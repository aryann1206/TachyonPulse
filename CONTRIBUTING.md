# Contributing to TachyonPulse

Thank you for your interest in contributing! This document outlines the development workflow.

## Development Setup

```bash
# Clone and enter
git clone https://github.com/tachyonpulse/tachyonpulse.git
cd tachyonpulse

# Install in development mode with dev dependencies
pip install -e .[dev]

# Install pre-commit hooks
pre-commit install

# Verify setup
pytest -v
ruff check src tests
pyright src
```

## Coding Standards

- **Python**: 3.15+ (type hints required, `strict` mode)
- **Formatter**: Ruff (line length 100, double quotes)
- **Linter**: Ruff (all rules enabled except S101, TRY003 in tests)
- **Type Checker**: Pyright (strict mode)
- **Tests**: pytest with asyncio support

## Commit Convention

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body>

<footer>
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `chore`, `build`, `ci`

Examples:
- `feat(sampler): add async-aware stack walking`
- `fix(detector): handle cancelled tasks in blocker detection`
- `docs: update CLI reference for diff command`

## Pull Request Process

1. Create feature branch from `main`
2. Make changes with tests
3. Ensure all CI checks pass (lint, typecheck, test, build)
4. Open PR with clear description
5. Address review feedback
6. Squash and merge

## Testing

```bash
# Run all tests
pytest -v

# Run with coverage
pytest --cov=src/tachyonpulse --cov-report=html

# Run integration tests (requires root)
pytest -m integration

# Run slow tests
pytest -m slow
```

## Adding New Features

1. Check existing issues or open a new one
2. Design the API (CLI first, then implementation)
3. Write tests first (TDD)
4. Implement with type hints
5. Add documentation
6. Update CHANGELOG.md

## Release Process

1. Update version in `pyproject.toml`
2. Update `CHANGELOG.md`
3. Create release PR
4. After merge, tag: `git tag vX.Y.Z`
5. GitHub Actions builds and publishes to PyPI

## Architecture Overview

```
src/tachyonpulse/
├── cli.py              # Main CLI entry
├── sampler/            # PID attachment & sampling (PEP 799)
├── detector/           # Event-loop blocker detection (sys.monitoring)
├── compiler/           # Folded profile parsing & diffing
├── dashboard/          # Live WebSocket dashboard (FastAPI + React)
├── watcher/            # Health monitoring & auto-dump
└── analyzer/           # Post-mortem dump analysis
```

## Getting Help

- GitHub Issues: bugs and feature requests
- GitHub Discussions: questions and ideas
- Discord: real-time chat (link in repo)

---

**Code of Conduct**: Be respectful, inclusive, and constructive.