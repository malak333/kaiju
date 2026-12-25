#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Body/MonsterBodyComponent.h"
#include "City/StreetProps.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Effects/KaijuEffects.h"
#include "Engine/StaticMeshActor.h"
#include "Rules/LyingRules.h"

using namespace KaijuTest;

namespace
{
	/** How far the bones of a lying body are in the walls that stand, in metres. The arms of whoever flies or gets up don't count, and neither does the nose of a wolf who is nearly on her feet. */
	double StuckIn(FArena& Arena, const AMonsterCharacter* Monster)
	{
		TArray<FLyingWall> Around;
		for (ADestructibleBuilding* Building : City(Arena).GetBuildings())
		{
			if (Building->IsStanding())
			{
				Around.Add({ Building->GetFootprint(), Building->GetGround() + Building->GetHeight() });
			}
		}
		FLyingBody Lying = Monster->GetLying();
		const EMonsterState State = Monster->GetMonsterMovement()->GetFight().State;
		if (State == EMonsterState::Launched || State == EMonsterState::GettingUp) { Lying.Arms.Empty(); }
		if (State == EMonsterState::GettingUp && Monster->GetData()->Front > Monster->GetData()->Radius) { Lying.Trunk.Pop(); }
		return KaijuRules::DeepIn(Lying, Around) - Lying.Flesh;
	}

	UStaticMeshComponent* Park(FArena& Arena, const FVector& At)
	{
		AStaticMeshActor* Car = Arena.Wrapper.GetTestWorld()->SpawnActorDeferred<AStaticMeshActor>(AStaticMeshActor::StaticClass(), FTransform(FRotator::ZeroRotator, At * Kaiju::Metre, FVector(4.6, 1.9, 1.5)));
		Car->SetMobility(EComponentMobility::Movable);
		UStaticMeshComponent* Shape = Car->GetStaticMeshComponent();
		Shape->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube")));
		Shape->ComponentTags.Add(TEXT("Car"));
		Shape->SetCollisionProfileName(TEXT("PhysicsActor"));
		Shape->SetSimulatePhysics(true);
		Car->FinishSpawning(FTransform::Identity, true);
		return Shape;
	}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuWayOutTest, "Kaiju.Rules.Lying.WayOut", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuWayOutTest::RunTest(const FString&)
{
	// A body 50 m long and 32 m wide at the shoulders, with its head towards x
	FLyingBody Body;
	for (double X = -25.0; X < 23.0; X += 3.0)
	{
		Body.Trunk.Add(FVector(X, 0.0, 7.0));
	}
	for (const double Side : { -1.0, 1.0 })
	{
		Body.Trunk.Add(FVector(12.0, 13.0 * Side, 7.0));
		Body.Trunk.Add(FVector(-25.0, 6.5 * Side, 7.0));
	}
	const auto Lie = [&](FVector2D& Middle, double& Yaw, double& Turning, TConstArrayView<FLyingWall> Walls)
	{
		FLyingBody Now;
		Now.Middle = Middle;
		for (const FVector& Place : Body.Trunk)
		{
			Now.Trunk.Add(FVector(Middle, 0.0) + FRotator(0.0, Yaw, 0.0).RotateVector(Place));
		}
		const double Deep = KaijuRules::DeepIn(Now, Walls);
		Turning = KaijuRules::TurnOutOf(Now, Walls, Turning);
		const FVector2D Out = KaijuRules::SlideOutOf(Now, Walls, Turning);
		const double Turn = FMath::Clamp(Turning, -2.0, 2.0);
		Middle += Out.GetSafeNormal() * FMath::Min(Out.Size(), 0.4);
		Yaw += Turn;
		Turning -= Turn;
		return Deep;
	};
	const auto Wall = [](const FVector2D& Center, const FVector2D& Half) { FLyingWall One; One.Print = { Center, Half, 0.0 }; One.Top = 50.0; return One; };

	const FLyingWall Ahead = Wall(FVector2D(59, 0), FVector2D(50, 100));
	for (const double Start : { 0.0, 45.0, 90.0, 180.0, 250.0 })
	{
		FVector2D Middle = FVector2D::ZeroVector;
		double Yaw = Start, Turning = 0.0, Deep = 1.0;
		int32 Steps = 0;
		for (; Deep > 0.01 && Steps < 200; ++Steps)
		{
			Deep = Lie(Middle, Yaw, Turning, MakeArrayView(&Ahead, 1));
		}
		TestTrue(TEXT("Straight back out of a wall, without turning"), Deep <= 0.01 && Middle.X > -21.0 && FMath::Abs(Middle.Y) < 0.1 && FMath::Abs(Yaw - Start) < 1.0);
	}
	FLyingWall Low = Ahead;
	Low.Top = 5.0;
	TestEqual(TEXT("A wall lower than the body doesn't matter"), KaijuRules::DeepIn(Body, MakeArrayView(&Low, 1)), 0.0);

	// The crossing of an avenue 40 m wide with a street 30 m wide: anywhere, and whichever way it lies
	FRandomStream Random(7);
	int32 Late = 0, Restless = 0;
	double Turned = 0.0, Moved = 0.0;
	TArray<FLyingWall> Corners;
	for (const FVector2D& One : { FVector2D(1, 1), FVector2D(1, -1), FVector2D(-1, 1), FVector2D(-1, -1) })
	{
		Corners.Add(Wall(FVector2D(90, 55) * One, FVector2D(70, 40)));
	}
	for (int32 I = 0; I < 400; ++I)
	{
		FVector2D Middle;
		do
		{
			Middle = FVector2D(Random.FRandRange(-80.f, 80.f), Random.FRandRange(-60.f, 60.f));
		}
		while (Corners.ContainsByPredicate([&](const FLyingWall& One) { return One.Print.Distance(Middle) < 9.0; }));
		const FVector2D From = Middle;
		const double Start = Random.FRandRange(0.f, 360.f);
		double Yaw = Start, Turning = 0.0, Deep = 0.0;
		for (int32 Step = 0; Step < 150; ++Step)
		{
			Deep = Lie(Middle, Yaw, Turning, Corners);
		}
		const FVector2D Rests = Middle;
		const double Lies = Yaw;
		Lie(Middle, Yaw, Turning, Corners);
		// Its shoulders and the flesh around them are wider than the street by a metre on each side.
		Late += Deep > 2.0 ? 1 : 0;
		Restless += FVector2D::Distance(Rests, Middle) > 0.02 || FMath::Abs(Yaw - Lies) > 0.02 ? 1 : 0;
		Turned = FMath::Max(Turned, FMath::Abs(Yaw - Start));
		Moved = FMath::Max(Moved, FVector2D::Distance(From, Middle));
	}
	AddInfo(FString::Printf(TEXT("At a crossing: turns %.0f degrees and slides %.0f m at most, %d still in a wall, %d never at rest"), Turned, Moved, Late, Restless));
	TestEqual(TEXT("It always finds room in the street"), Late, 0);
	TestEqual(TEXT("And then lies still"), Restless, 0);
	TestTrue(TEXT("Without spinning around"), Turned < 100.0 && Moved < 25.0);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuLandsAtTest, "Kaiju.Rules.Lying.LandsAt", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuLandsAtTest::RunTest(const FString&)
{
	// He stands at 0 with a fist 20 m ahead. She is a long body that faces him, with her muzzle at 28.
	FLyingBody He, She;
	for (double Z = 2.0; Z < 46.0; Z += 4.0) { He.Trunk.Add(FVector(0, 0, Z)); }
	He.Arms = { FVector(8, -9, 30), FVector(20, -3, 24), FVector(4, 10, 18) };
	She.Middle = FVector2D(45, 0);
	for (double X = 28.0; X < 62.0; X += 3.0) { She.Trunk.Add(FVector(X, 0, 22)); }
	const auto Touches = [](const FVector& At, const FLyingBody& Body, double Thick)
	{
		double Least = 1e9;
		for (const FVector& Place : Body.Below(1e9)) { Least = FMath::Min(Least, FVector::Dist(At, Place)); }
		return Least > Thick * 0.55 && Least < Thick * 1.45;
	};
	const FVector Punch = KaijuRules::LandsAt(He, She, 5.0);
	TestTrue(FString::Printf(TEXT("A punch lands on her muzzle, on his side of it (%s)"), *Punch.ToCompactString()), Punch.X > 19.0 && Punch.X < 24.0 && Punch.Z > 22.0 && Punch.Z < 25.0 && Touches(Punch, She, 5.0));
	const FVector Bite = KaijuRules::LandsAt(She, He, 7.0);
	TestTrue(FString::Printf(TEXT("And a bite on whatever of him is nearest to her jaws, on her side (%s)"), *Bite.ToCompactString()), Bite.X > 23.0 && Touches(Bite, He, 7.0));
	He.Arms.Add(FVector(33, 2, 21));
	const FVector Deep = KaijuRules::LandsAt(He, She, 5.0);
	TestTrue(FString::Printf(TEXT("A fist deep in her went in where it came from (%s)"), *Deep.ToCompactString()), Deep.X < 33.0 && Deep.Y > 0.0);
	TestFalse(TEXT("Two bodies in one place are no trouble"), KaijuRules::LandsAt(She, She, 5.0).ContainsNaN() || KaijuRules::LandsAt(FLyingBody(), FLyingBody(), 5.0).ContainsNaN());
	return true;
}

KAIJU_WORLD_TEST(FKaijuLyingWallsTest, "Lying.Walls")

bool FKaijuLyingWallsTest::RunTest(const FString&)
{
	enum { Thrown, Launched, Falls, Pinned };
	const TCHAR* Ways[] = { TEXT("thrown into"), TEXT("launched beside"), TEXT("knocked out beside"), TEXT("pinned beside") };
	for (const EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
	{
		const double Radius = UMonsterData::MakeStarting(Kind)->Radius;
		for (const int32 How : { Thrown, Launched, Falls, Pinned })
		{
			for (const double Yaw : { 0.0, 60.0, 90.0, 180.0 })
			{
				// A tower's wall at 0, and it stands in front of it, or comes flying at it.
				FArena Arena;
				if (!Arena.Start(*this)) { return false; }
				Put(Arena, EBuildingClass::Strong, FVector(17, 0, 0), 200.0, FVector2D(34.0, 200.0));
				AMonsterCharacter* Monster = Arena.Add(Kind, FVector(How == Thrown ? -60.0 : -Radius - 1.0, 0, 0));
				UMonsterMovementComponent* Legs = Monster->GetMonsterMovement();
				Legs->SetHeading(Yaw);
				Arena.Run(0.2);
				const FVector From = Monster->GetFeet();
				switch (How)
				{
				case Thrown: Throw(Monster, FVector(55, 8, 16)); break;
				case Launched: Throw(Monster, FVector(6, 3, 18)); break;
				case Falls: Monster->Fall(); break;
				default: Legs->Pin(FVector2D(1, 0)); break;
				}
				double Worst = 0.0, Entered = -1.0, Out = -1.0, Down = 0.0;
				Arena.Run(How == Falls ? 4.0 : 6.0, [&]
				{
					if (!Legs->GetFight().IsDown())
					{
						return;
					}
					const double Deep = StuckIn(Arena, Monster);
					Down += Arena.Frame;
					Worst = FMath::Max(Worst, Deep);
					Entered = Deep > 0.5 && Entered < 0.0 ? Down : Entered;
					Out = Deep > 0.5 ? Down : Out;
				});
				AddInfo(FString::Printf(TEXT("%s, facing %.0f, %s a tower: up to %.1f m in the wall for %.1f of %.1f s; ends %.1f m from where it was, faces %.0f"), Kind == EMonsterKind::Golem ? TEXT("Golem") : TEXT("Fenrir"),
					Yaw, Ways[How], Worst, Out - Entered, Down, FVector::Dist2D(From, Monster->GetFeet()) / Kaiju::Metre, Monster->GetActorRotation().Yaw));
				TestTrue(TEXT("It lies in front of the wall, not in it"), Down > 1.0 && Out - Entered < 1.0);
				if (How == Thrown)
				{
					TestTrue(TEXT("And meets it with its flank"), Worst < 9.0);
				}
			}
		}

		// Across an avenue between two towers there is no room for it.
		for (const double Wide : { 40.0, 30.0 })
		{
			FArena Arena;
			if (!Arena.Start(*this)) { return false; }
			Put(Arena, EBuildingClass::Strong, FVector(Wide * 0.5 + 17.0, 0, 0), 200.0, FVector2D(34.0, 200.0));
			Put(Arena, EBuildingClass::Strong, FVector(-Wide * 0.5 - 17.0, 0, 0), 200.0, FVector2D(34.0, 200.0));
			AMonsterCharacter* Monster = Arena.Add(Kind, FVector(2, 0, 0));
			Monster->GetMonsterMovement()->SetHeading(Kind == EMonsterKind::Golem ? 0.0 : 10.0);
			Arena.Run(0.2);
			Monster->Fall();
			double Worst = 0.0;
			Arena.Run(1.6, [&] { Worst = FMath::Max(Worst, StuckIn(Arena, Monster)); });
			const double Deep = StuckIn(Arena, Monster), Yaw = Monster->GetActorRotation().Yaw;
			Arena.Run(1.0);
			AddInfo(FString::Printf(TEXT("%s knocked out across a street %.0f m wide: up to %.1f m in the walls, %.1f m at rest, comes round to %.0f"),
				Kind == EMonsterKind::Golem ? TEXT("Golem") : TEXT("Fenrir"), Wide, Worst, Deep, Yaw));
			// Even with his arms at his sides he is wider than a street of 30 m.
			TestTrue(TEXT("It comes round along the street"), Deep < (Wide < 35.0 ? 8.0 : 1.5));
			TestEqual(TEXT("And lies still"), Monster->GetActorRotation().Yaw, Yaw, 0.5);
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuLyingFlatTest, "Lying.Flat")

bool FKaijuLyingFlatTest::RunTest(const FString&)
{
	// Whatever happened to it before, a beaten monster lies on the street with everything it has: he on his back, she on her right side.
	const FVector Throws[] = { FVector::ZeroVector, FVector(-16, 0, 14), FVector(16, 0, 14), FVector(0, -16, 14), FVector(0, 16, 14) };
	for (int32 Case = 0; Case < 4; ++Case)
	{
		const EMonsterKind Kind = Case % 2 == 0 ? EMonsterKind::Golem : EMonsterKind::Fenrir;
		const bool bGolem = Kind == EMonsterKind::Golem;
		// The throw was the last blow, or it had got up again after it.
		const bool bLast = Case >= 2;
		for (const FVector& Before : Throws)
		{
			if (bLast && Before.IsZero())
			{
				continue;
			}
			FArena Arena;
			if (!Arena.Start(*this)) { return false; }
			AMonsterCharacter* Monster = Arena.Add(Kind);
			Monster->GetMonsterMovement()->SetHeading(0.0);
			if (!Before.IsZero())
			{
				Throw(Monster, Before);
			}
			if (!Before.IsZero() && !bLast)
			{
				Arena.TimeUntil([&] { return Monster->GetMonsterMovement()->GetFight().State == EMonsterState::Free; }, [] {});
				Arena.Run(0.6);
			}
			Monster->Fall();
			Arena.Run(bLast ? 6.0 : 3.0);
			const FBodyMotion& Motion = Monster->GetBody()->GetMotion();
			const FVector Head = Motion.GetStance().Joints[Motion.GetRig().Find(TEXT("head"))];
			double Ends = 0.0, Under = 1e9;
			FString Highest, Lowest;
			for (const TCHAR* Name : { TEXT("hand_l"), TEXT("hand_r"), TEXT("foot_l"), TEXT("foot_r"), TEXT("paw_l"), TEXT("paw_r"), TEXT("toes_l"), TEXT("toes_r"), TEXT("tail_4") })
			{
				const int32 Index = Motion.GetRig().Find(Name);
				if (Index == INDEX_NONE)
				{
					continue;
				}
				const double Height = Motion.GetStance().Joints[Index].Z;
				if (Height > Ends)
				{
					Ends = Height;
					Highest = Name;
				}
				if (Height < Under)
				{
					Under = Height;
					Lowest = Name;
				}
			}
			AddInfo(FString::Printf(TEXT("%s, thrown %.0f %.0f %s: head at %.0f %.0f, %.1f m up, %s %.1f m, %s %.1f m"), bGolem ? TEXT("Golem") : TEXT("Fenrir"), Before.X, Before.Y, bLast ? TEXT("by the last blow") : TEXT("before"),
				Head.X, Head.Y, Head.Z, *Highest, Ends, *Lowest, Under));
			TestTrue(TEXT("Nothing of it hangs in the air"), Ends < 5.5 && Head.Z < (bGolem ? 10.5 : 5.0));
			TestTrue(TEXT("And nothing is buried"), Under > -1.0);
			TestTrue(TEXT("He went over backwards"), !bGolem || bLast || Head.X < -10.0);
		}
	}

	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	Arena.Add(EMonsterKind::Fenrir, FVector(-30, 4, 0));
	Golem->GetMonsterMovement()->SetHeading(0.0);
	Golem->Fall();
	Arena.Run(3.0);
	const FBodyMotion& Motion = Golem->GetBody()->GetMotion();
	TestTrue(TEXT("But not onto someone who struck him from behind"), Motion.GetStance().Joints[Motion.GetRig().Find(TEXT("head"))].X > 10.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuLyingUnderTest, "Lying.Under")

bool FKaijuLyingUnderTest::RunTest(const FString&)
{
	for (const EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
	{
		for (const bool bThrown : { false, true })
		{
			FArena Arena;
			if (!Arena.Start(*this)) { return false; }
			// A lamp every 8 m, and a small house behind him or beside her
			AStreetProps* Street = Arena.Wrapper.GetTestWorld()->SpawnActorDeferred<AStreetProps>(AStreetProps::StaticClass(), FTransform::Identity);
			FStreetPropKind& Lamps = Street->Kinds.AddDefaulted_GetRef();
			Lamps.Mesh = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
			Lamps.Height = 8.5f;
			for (int32 X = -20; X <= 20; ++X)
			{
				for (int32 Y = -10; Y <= 10; ++Y)
				{
					Lamps.Places.Add(FTransform(FVector(X * 8.0, Y * 8.0, 0.0) * Kaiju::Metre));
				}
			}
			Street->FinishSpawning(FTransform::Identity);
			ADestructibleBuilding* House = Kind == EMonsterKind::Golem ? Put(Arena, EBuildingClass::Weak, FVector(-37, 0, 0), 13.0, FVector2D(44, 34)) : Put(Arena, EBuildingClass::Weak, FVector(0, -27, 0), 13.0, FVector2D(44, 34));
			AMonsterCharacter* Monster = Arena.Add(Kind, FVector(bThrown ? 90.0 : 0.0, 0, 0));
			TArray<UStaticMeshComponent*> Cars;
			for (const FVector2D& One : { FVector2D(18, 0), FVector2D(9, 3), FVector2D(-9, 3), FVector2D(14, -8), FVector2D(0, 70) })
			{
				Cars.Add(Park(Arena, FVector(One, 0.8)));
			}
			int32 Lands = 0;
			double Waits = 0.0, Top = 0.0;
			Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuEffects>()->OnDown.AddLambda([&](const AMonsterCharacter& One, const FVector&, double)
			{
				++Lands;
				Top = FBox(One.GetLying().Trunk).Max.Z;
			});
			if (bThrown) { Throw(Monster, FVector(-26, 0, 16)); }
			else { Monster->Fall(); }
			Arena.Run(2.2, [&] { Waits += Lands == 0 ? Arena.Frame : 0.0; });
			TestEqual(TEXT("It comes down once"), Lands, 1);
			AddInfo(FString::Printf(TEXT("Hits the street after %.2f s, with nothing of its trunk higher than %.0f m"), Waits, Top));
			if (!bThrown)
			{
				TestTrue(TEXT("With a crash when its shoulders do, not when it loses its feet"), Waits > 0.12 && Waits < 0.6);
				TestTrue(TEXT("Cars under it are flat, and the others are not"), Cars.ContainsByPredicate([](const UStaticMeshComponent* Car) { return Car->ComponentHasTag(TEXT("Flat")); }) && !Cars.Last()->ComponentHasTag(TEXT("Flat")));
				TestTrue(TEXT("Nor do they move"), FVector::Dist2D(Cars.Last()->GetComponentLocation() / Kaiju::Metre, FVector(0, 70, 0)) < 1.0);
			}

			const UInstancedStaticMeshComponent* Layer = Street->FindComponentByClass<UInstancedStaticMeshComponent>();
			const TArray<FVector> Low = Monster->GetLying().Below(9.0);
			int32 Under = 0, Standing = 0, Far = 0;
			for (int32 I = 0; I < Layer->GetInstanceCount(); ++I)
			{
				FTransform Where;
				Layer->GetInstanceTransform(I, Where, true);
				double Off = 1e9;
				for (const FVector& Bone : Low)
				{
					Off = FMath::Min(Off, FVector::Dist2D(Bone, Lamps.Places[I].GetLocation() / Kaiju::Metre));
				}
				const bool bStands = Where.GetUnitAxis(EAxis::Z).Z > 0.99;
				Under += Off < 6.0 ? 1 : 0;
				Standing += Off < 6.0 && bStands ? 1 : 0;
				Far += Off > 25.0 && House->GetFootprint().Distance(FVector2D(Lamps.Places[I].GetLocation()) / Kaiju::Metre) > 20.0 && !bStands && !bThrown ? 1 : 0;
			}
			AddInfo(FString::Printf(TEXT("%s %s: %d lamps under it and right beside it, %d still stand, %d fell for no reason; the small house %s"), Kind == EMonsterKind::Golem ? TEXT("Golem") : TEXT("Fenrir"),
				bThrown ? TEXT("thrown") : TEXT("knocked out"), Under, Standing, Far, House->IsStanding() ? TEXT("stands") : TEXT("falls")));
			TestTrue(TEXT("Nothing stands under it or right beside it"), Under >= 8 && Standing == 0);
			TestEqual(TEXT("But the rest of the street is left alone"), Far, 0);
			if (!bThrown)
			{
				TestFalse(TEXT("No small house carries it"), House->IsStanding());
			}
		}
	}
	return true;
}

#endif
