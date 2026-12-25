#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Match/FallDanger.h"

using namespace KaijuTest;

namespace
{
	/** What the HUD would warn this monster of right now */
	FFallDanger DangerOf(FArena& Arena, const AMonsterCharacter& Who, const FVector2D& Aside = FVector2D::ZeroVector)
	{
		return KaijuFalls::DangerAt(*Arena.Wrapper.GetTestWorld(), FVector2D(Who.GetActorLocation()) / Kaiju::Metre + Aside, Who.GetData()->Radius, Who.GetData()->Height, &Who);
	}
}

KAIJU_WORLD_TEST(FKaijuFallWarningTest, "FallWarning")

bool FKaijuFallWarningTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	ADestructibleBuilding* Block = Put(Arena, EBuildingClass::Medium, FVector(-60, 0, 0));
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(0, 6, 0));
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(0, 80, 0));
	TestFalse(TEXT("Nothing falls, nothing to say"), !!DangerOf(Arena, *Golem));
	City(Arena).Hit(*Block, Blow(FVector2D(1, 0), 1000.0));

	const FFallDanger Danger = DangerOf(Arena, *Golem);
	TestTrue(TEXT("Told from the first moment"), Danger.Building == Block);
	TestFalse(TEXT("Not who stands beside it"), !!DangerOf(Arena, *Fenrir));
	TestTrue(TEXT("The way out is the near side, not along the fall"), Danger.WayOut.Y > 0.9);
	TestFalse(TEXT("And that far is out of it"), !!DangerOf(Arena, *Golem, Danger.WayOut * (Danger.Distance + 0.5)));

	const double Takes = Arena.TimeUntil([&] { return Golem->GetHealth() < 4800.0; }, [] {});
	TestEqual(TEXT("The bar runs out when it hits"), Takes, Danger.TimeLeft, 0.1);
	TestFalse(TEXT("What has hit him is no danger any more"), !!DangerOf(Arena, *Golem));

	// Brought down by whoever goes through it: it can't hit them, so it doesn't chase them away either.
	ADestructibleBuilding* House = Put(Arena, EBuildingClass::Weak, FVector(60, 80, 0));
	City(Arena).Hit(*House, Blow(FVector2D(-1, 0), 0.0), true, Fenrir);
	Fenrir->SetActorLocation(FVector(35, 80, Fenrir->GetActorLocation().Z / Kaiju::Metre) * Kaiju::Metre);
	TestFalse(TEXT("She who is spared isn't warned"), !!DangerOf(Arena, *Fenrir));
	TestTrue(TEXT("Anyone else in her place would be"), !!KaijuFalls::DangerAt(*Arena.Wrapper.GetTestWorld(), FVector2D(35, 80), 14.0, 50.0, Golem));
	const double Health = Fenrir->GetHealth();
	Arena.Run(5.0);
	TestEqual(TEXT("And rightly so"), Fenrir->GetHealth(), Health);
	return true;
}

#endif
