"""Commands: driving ports for the use cases that change something.

A command changes Discord, the database or the muted guests, and returns at
most what the caller needs to reply: CreateChannel returns the new channel's
ID, and SetNameAndLimit and RenameChannel the name they set.
"""
