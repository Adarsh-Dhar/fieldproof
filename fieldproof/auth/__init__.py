"""FieldProof authentication and authorisation.

Individual user accounts, server-side revocable sessions, role-based
permissions and reviewer credential verification. The shared API key remains
for service-to-service/script access in development; production requires it
as an *additional* factor alongside user sessions.
"""
