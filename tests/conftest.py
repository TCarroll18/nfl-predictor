"""Settings for every test."""

import os

os.environ["SITE_DATA"] = "local"  # the pages never download anything during a test
