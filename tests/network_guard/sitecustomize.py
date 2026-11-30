"""Inherited by test subprocesses before application imports; never installed in the app."""

import socket


def forbidden(*args, **kwargs):
    raise AssertionError("network access is forbidden in synthetic subprocesses")


socket.socket.connect = forbidden
socket.socket.connect_ex = forbidden
socket.socket.sendto = forbidden
socket.getaddrinfo = forbidden
