# SPDX-License-Identifier: AGPL-3.0-or-later
"""Translations, shared with the GNOME extension."""
import gettext
import pathlib

_ = gettext.translation("headphones-control", pathlib.Path(__file__).resolve().parent / "locale",
                        fallback=True).gettext
