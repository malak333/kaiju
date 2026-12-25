#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Combat/KaijuCombatSubsystem.h"
#include "Components/DecalComponent.h"
#include "UObject/UObjectIterator.h"

using namespace KaijuTest;

namespace
{
	/** How many places of broken street there are that reach at least this far, in metres. Fading ones count. */
	int32 CracksWiderThan(FArena& Arena, double Radius)
	{
		int32 Found = 0;
		for (TObjectIterator<UDecalComponent> It; It; ++It)
		{
			Found += It->GetWorld() == Arena.Wrapper.GetTestWorld() && IsValid(It->GetOwner()) && It->DecalSize.Y > Radius * Kaiju::Metre ? 1 : 0;
		}
		return Found;
	}
}

KAIJU_WORLD_TEST(FKaijuCracksTest, "Street.Cracks")

bool FKaijuCracksTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(0, 300, 0));
	Arena.Run(3.0, [&] { Fenrir->AddMovementInput(FVector::ForwardVector); });
	TestEqual(TEXT("She is too light to break the street by running"), CracksWiderThan(Arena, 0.0), 0);

	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	Arena.Run(25.0, [&] { Golem->AddMovementInput(FVector::ForwardVector); });
	const int32 Steps = CracksWiderThan(Arena, 0.0);
	TestTrue(TEXT("His feet leave prints, and the oldest make room"), Steps >= 14 && Steps <= 18);
	TestEqual(TEXT("But no craters"), CracksWiderThan(Arena, 15.0), 0);

	Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Arena.Run(2.5);
	TestEqual(TEXT("The hammer blow leaves one"), CracksWiderThan(Arena, 20.0), 1);
	for (TObjectIterator<UDecalComponent> It; It; ++It)
	{
		if (It->GetWorld() == Arena.Wrapper.GetTestWorld())
		{
			TestEqual(TEXT("It lies on the street"), It->GetComponentLocation().Z, 0.0, 1.0);
			TestTrue(TEXT("Seen from above"), It->GetForwardVector().Z < -0.999);
		}
	}

	FKaijuWave& Wave = Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuCombatSubsystem>()->OnWave;
	for (int32 I = 0; I < 30; ++I)
	{
		Wave.Broadcast(FVector(I * 30.0 - 400.0, -200.0, 0.0) * Kaiju::Metre, 100.0);
		Arena.Run(0.1);
	}
	Arena.Run(3.0);
	TestEqual(TEXT("Blow after blow, and the oldest have faded"), CracksWiderThan(Arena, 20.0), 14);
	Wave.Broadcast(FVector(0.0, 0.0, 60.0) * Kaiju::Metre, 100.0);
	Arena.Run(3.0);
	TestEqual(TEXT("Nothing breaks high above the street"), CracksWiderThan(Arena, 20.0), 14);
	return true;
}

#endif
