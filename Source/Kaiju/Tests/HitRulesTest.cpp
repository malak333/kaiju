#include "Misc/AutomationTest.h"
#include "Rules/HitRules.h"

#if WITH_DEV_AUTOMATION_TESTS

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuLaunchTest, "Kaiju.Rules.Launch", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuLaunchTest::RunTest(const FString&)
{
	constexpr float Golem = 3.f, Fenrir = 1.f;
	TestEqual(TEXT("Golem's 35 m/s hit throws Fenrir"), KaijuRules::LaunchSpeed(35.f, Golem, Fenrir), 60.62f, 0.05f);
	TestEqual(TEXT("Fenrir's 35 m/s hit barely moves Golem"), KaijuRules::LaunchSpeed(35.f, Fenrir, Golem), 20.21f, 0.05f);
	TestEqual(TEXT("Equal masses keep the move's speed"), KaijuRules::LaunchSpeed(35.f, Golem, Golem), 35.f, 0.001f);
	TestEqual(TEXT("A move with no launch throws nobody"), KaijuRules::LaunchSpeed(0.f, Golem, Fenrir), 0.f);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuCrashTest, "Kaiju.Rules.Crash", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuCrashTest::RunTest(const FString&)
{
	TestEqual(TEXT("60 m/s into a tower"), KaijuRules::CrashDamage(60.f), 90.f, 0.001f);
	TestEqual(TEXT("The safe speed doesn't hurt"), KaijuRules::CrashDamage(15.f), 0.f);
	TestEqual(TEXT("Slower never heals"), KaijuRules::CrashDamage(5.f), 0.f);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuHitPauseTest, "Kaiju.Rules.HitPause", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuHitPauseTest::RunTest(const FString&)
{
	TestEqual(TEXT("Lightest bite"), KaijuRules::HitPause(25.f), 0.05f, 0.0001f);
	TestEqual(TEXT("Heaviest hit"), KaijuRules::HitPause(160.f), 0.15f, 0.0001f);
	TestEqual(TEXT("Never longer than the limit"), KaijuRules::HitPause(1000.f), 0.15f, 0.0001f);
	TestTrue(TEXT("Heavier hits pause longer"), KaijuRules::HitPause(140.f) > KaijuRules::HitPause(45.f));
	return true;
}

#endif
