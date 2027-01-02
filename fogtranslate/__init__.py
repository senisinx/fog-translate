"""Fog Translate – live translation of the Dead by Daylight chat.

Reads only screen pixels of a region the user marks, lets Claude read and translate the chat lines and shows the
translation in a click-through window. Never sends input to the game, never opens the game process, never reads
game files.
"""
import os

# FTR-0033 (measured on 24 cores): numpy's OpenBLAS sets memory aside for a thread per core as soon as it loads – 796 MB
# instead of 21 MB. The only matrix product here (change.py, a grey picture) is as fast with one. Set before any module
# loads numpy; a value of the user's stays.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

__version__ = "1.2"
