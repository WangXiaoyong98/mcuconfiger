"""SP28038 database specs (IP files, clock tree, chip summary).

Every ``ip_<name>.py`` module exposes ``build(ctx) -> IP`` and the constant
``DEFINE`` (the IP file stem, ``chipdata.device.Peripheral.define``).
``csp/tools/database/build.py`` renders them into resources/database.
"""
