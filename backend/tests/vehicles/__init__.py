"""fleet-overview-emissions-widgets test package.

Lives alongside the existing ``backend/tests/modules/vehicles/`` test
package. Per the spec's design plan
(``docs/specs/fleet-overview-emissions-widgets/design.md``), the new
authoritative-helper unit tests + the new emission-standard endpoint
integration tests live here under ``backend/tests/vehicles/`` so they
sit next to the boundary files declared by tasks.md and don't clobber
the existing ``test_stats.py`` module from ``fleet-overview-dashboard``.
"""
