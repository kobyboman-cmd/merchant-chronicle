"""
Root test runner for targeted unit tests.
Runs tests from tests/test_engine.py.
"""

import unittest
from tests.test_engine import (
    TestEngineFixes,
    TestPhase2Mechanics,
    TestHighwayArbitrageAndMercenaryPsychology,
    TestAntiArbitrageAndMarketExecution,
    TestDominoEngineEmergence,
    TestPhase4WorldExpansion,
)
from tests.test_guilds import TestMerchantGuilds
from tests.test_wagon_layover import TestWagonLayover
from tests.test_cartographer import TestCartographer
from tests.test_gatehouse import TestGatehouseCustoms
from tests.test_realms_and_satellites import TestRealmsAndSatellites
from tests.test_rivals_and_equilibrium import TestRivalsAndEquilibrium
from tests.test_draft_and_speculation import TestDraftAndSpeculation
from tests.test_crises_and_layovers import TestCrisesAndLayovers
from tests.test_web_client import TestWebClient

if __name__ == "__main__":
    unittest.main()
