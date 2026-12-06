"""Offline tests for the software factory. Run from the repository root:

    python -B -m unittest discover -s factory/tests -t . -v
"""
import socket
import unittest


class NoNetwork(unittest.TestCase):
    """Base class: any socket connection attempt fails the test (the factory must work offline)."""

    def setUp(self):
        super().setUp()
        real = socket.socket.connect

        def refuse(*_a, **_k):
            raise AssertionError("network access attempted during an offline factory test")

        socket.socket.connect = refuse
        self.addCleanup(setattr, socket.socket, "connect", real)
