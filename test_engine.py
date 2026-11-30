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
from tests.test_realms_and_satellites import TestRealmsAndSatellites

if __name__ == "__main__":
    unittest.main()
