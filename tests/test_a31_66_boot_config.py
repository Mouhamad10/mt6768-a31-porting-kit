import unittest

from tools.a31_66_boot_config import audit


class BootConfigTest(unittest.TestCase):
    def test_exact_requirements_pass(self):
        requirements = "CONFIG_EXT4_FS=y\nCONFIG_DM_VERITY=y\n"
        result = audit(requirements, requirements)
        self.assertEqual("pass", result["status"])
        self.assertFalse(result["boundaries"]["physical_boot_verified"])

    def test_pstore_console_and_pmsg_are_audited(self):
        requirements = "CONFIG_PSTORE=y\nCONFIG_PSTORE_RAM=y\nCONFIG_PSTORE_CONSOLE=y\nCONFIG_PSTORE_PMSG=y\n"
        result = audit(requirements, requirements)
        self.assertEqual("y", result["groups"]["diagnostics"]["CONFIG_PSTORE_CONSOLE"])
        self.assertEqual("y", result["groups"]["diagnostics"]["CONFIG_PSTORE_PMSG"])

    def test_empty_requirements_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "No CONFIG requirements found"):
            audit("CONFIG_MMC_MTK=y\n", "# malformed or empty fragment\n")

    def test_missing_or_module_setting_fails(self):
        result = audit(
            "CONFIG_EXT4_FS=y\nCONFIG_DM_VERITY=m\n",
            "CONFIG_EXT4_FS=y\nCONFIG_DM_VERITY=y\nCONFIG_F2FS_FS=y\n",
        )
        self.assertEqual("fail", result["status"])
        self.assertEqual("m", result["mismatches"]["CONFIG_DM_VERITY"]["actual"])
        self.assertEqual("absent", result["mismatches"]["CONFIG_F2FS_FS"]["actual"])


    def test_report_contains_exact_platform_requirements(self):
        requirements = "CONFIG_ARCH_MEDIATEK=y\nCONFIG_MMC_MTK=y\n"
        result = audit(requirements, requirements)
        self.assertEqual({"expected": "y", "actual": "y"},
                         result["requirements"]["CONFIG_ARCH_MEDIATEK"])
        self.assertEqual("y", result["groups"]["storage"]["CONFIG_MMC_MTK"])
        self.assertEqual("absent", result["groups"]["platform"]["CONFIG_MTK_PMIC_WRAP"])

    def test_partially_malformed_requirements_rejected(self):
        for malformed in ("CONFIG_MMC_MTK=y\\nCONFIG_ARCH_MEDIATEK=y",
                          "CONFIG_ARCH_MEDIATEK", "invalid line"):
            with self.subTest(malformed=malformed), self.assertRaisesRegex(ValueError, "Malformed"):
                audit("CONFIG_MMC_MTK=y\n", "CONFIG_MMC_MTK=y\n" + malformed)

    def test_duplicate_requirements_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit("CONFIG_MMC_MTK=y\n", "CONFIG_MMC_MTK=n\nCONFIG_MMC_MTK=y\n")


if __name__ == "__main__":
    unittest.main()
