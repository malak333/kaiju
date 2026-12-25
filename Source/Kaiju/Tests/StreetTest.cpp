#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Combat/KaijuCombatSubsystem.h"
#include "Components/DecalComponent.h"
#include "Effects/KaijuSmoke.h"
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

KAIJU_WORLD_TEST(FKaijuSmokeTest, "Street.Smoke")

bool FKaijuSmokeTest::RunTest(const FString&)
{
	// Up a wall that faces the wind, and up one that faces away from it
	for (const double Storm : { 0.0, 1.0 })
	{
		const FVector2D Wind = UKaijuSmoke::WindIn(Storm);
		for (const FVector2D& Out : { FVector2D(1, 0), FVector2D(-1, 0), FVector2D(0, 1), FVector2D(0, -1) })
		{
			double Up = -1.0;
			bool bRises = true, bThrough = false;
			for (double Time = 0.0; Time < 16.0; Time += 0.1)
			{
				const FVector At = UKaijuSmoke::Path(Time, Out, 60.0, Wind);
				bRises &= At.Z > Up;
				bThrough |= At.Z < 59.0 && (FVector2D(At) | Out) < -0.01;
				Up = At.Z;
			}
			TestTrue(TEXT("It starts at the wall and climbs"), bRises && UKaijuSmoke::Path(0.0, Out, 60.0, Wind).IsNearlyZero());
			TestFalse(TEXT("Never through the house"), bThrough);
		}
	}
	const auto Leans = [](double Storm)
	{
		const FVector At = UKaijuSmoke::Path(10.0, FVector2D(1, 0), 60.0, UKaijuSmoke::WindIn(Storm));
		return FMath::RadiansToDegrees(FMath::Atan2(At.Size2D(), At.Z));
	};
	AddInfo(FString::Printf(TEXT("Leans %.0f degrees, and %.0f in the storm; %.0f m high after 16 s"), Leans(0.0), Leans(1.0), UKaijuSmoke::Path(16.0, FVector2D(1, 0), 60.0, FVector2D::ZeroVector).Z));
	TestTrue(TEXT("The storm bends it"), Leans(0.0) > 5.0 && Leans(0.0) < 25.0 && Leans(1.0) > 40.0);

	UBuildingData* Torn = UBuildingData::MakeBlock(EBuildingClass::Medium, FVector2D(60.0, 34.0), 80.0, 12.0);
	const FVector Blow30(-30.0, 2.0, 25.0);
	const UKaijuSmoke::FHearth Whole = UKaijuSmoke::HearthOf(*Torn, Blow30, 5.0);
	TestTrue(TEXT("Without a hole it burns above the blow"), Whole.Foot.Equals(FVector(-30.0, 2.0, 30.0), 0.01) && Whole.Out.Equals(FVector2D(-1.0, 0.0)) && Whole.Deep == 0.0);
	for (const FVector& Middle : { FVector(-28.0, 14.0, 30.0), FVector(10.0, -16.0, 50.0) })
	{
		FBuildingHole& Hole = Torn->Holes.AddDefaulted_GetRef();
		Hole.Middle = Middle;
		Hole.Reach = FVector(10.0);
	}
	const UKaijuSmoke::FHearth Corner = UKaijuSmoke::HearthOf(*Torn, Blow30, 5.0), Side = UKaijuSmoke::HearthOf(*Torn, FVector(12.0, -17.0, 45.0), 5.0);
	TestTrue(TEXT("A hole at the corner burns towards the blow"), Corner.Out.Equals(FVector2D(-1.0, 0.0)) && FMath::Abs(Corner.Foot.Y) < 14.1 && Corner.Foot.X == -30.0 && Corner.Deep > 1.0);
	TestTrue(TEXT("And one in a long wall out of that wall"), Side.Out.Equals(FVector2D(0.0, -1.0)) && Side.Foot.Equals(FVector(10.0, -17.0, 47.2), 0.01));

	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	const UKaijuSmoke& Smoke = *Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuSmoke>();
	ADestructibleBuilding* Tower = Put(Arena, EBuildingClass::Strong, FVector::ZeroVector);
	City(Arena).Hit(*Tower, Blow(FVector2D(1, 0), 100.0));
	Arena.Run(1.0);
	TestEqual(TEXT("A scratch doesn't burn"), Smoke.CountColumns(), 0);
	City(Arena).Hit(*Tower, Blow(FVector2D(1, 0), 200.0));
	Arena.Run(8.0);
	TestTrue(TEXT("A damaged tower does"), Smoke.CountColumns() == 1 && Smoke.CountPuffs() > 10);
	Tower->SetFade(0, 0.7);
	Arena.Run(0.5);
	TestEqual(TEXT("But not while a camera looks through it"), Smoke.CountPuffs(), 0);
	Tower->SetFade(0, 0.0);
	Arena.Run(0.5);
	TestTrue(TEXT("Then it is back"), Smoke.CountPuffs() > 10);
	City(Arena).Hit(*Tower, Blow(FVector2D(1, 0), 9999.0));
	Arena.Run(3.0);
	const int32 Drifts = Smoke.CountPuffs();
	TestTrue(TEXT("Nothing burns in a tower that falls, and what has risen drifts off"), Drifts > 5);
	Arena.Run(16.0);
	TestEqual(TEXT("Until it is gone"), Smoke.CountColumns(), 0);

	for (int32 I = 0; I < 14; ++I)
	{
		City(Arena).Hit(*Put(Arena, EBuildingClass::Weak, FVector(300.0 + I * 60.0, 300.0, 0.0), 13.0), Blow(FVector2D(0, 1), 30.0));
	}
	Arena.Run(20.0);
	TestEqual(TEXT("Only so many at once"), Smoke.CountColumns(), 10);
	return true;
}

#endif
