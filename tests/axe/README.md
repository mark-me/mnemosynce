# axe-core

`axe.min.js` is [axe-core](https://github.com/dequelabs/axe-core) 4.14.1 as npm has it, unchanged, under the Mozilla Public License 2.0 in `LICENSE`. `tests/test_accessibility.py` runs it in the pages of the web UI. It is for the tests only: the app does not serve it, and it is not in the Docker image.

To update it: `npm pack axe-core@<version>`, copy `axe.min.js` and `LICENSE` from the package, and change the version here.
