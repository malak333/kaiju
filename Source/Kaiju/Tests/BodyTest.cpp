#include "Body/BodyMotion.h"
#include "Body/MonsterBodyComponent.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Effects/KaijuEffects.h"
#include "Effects/KaijuSpray.h"
#include "Rules/MonsterRoster.h"
#include "Tests/Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

namespace
{
	/** Watches the feet that the finished pose really has, not the ones it was asked for. */
	struct FFeetWatch
	{
		TArray<FVector> Last;
		TArray<bool> WasDown;
		double WorstSlide = 0.0;
		double WorstMiss = 0.0;
		int32 Landings = 0;
		double Airborne = 0.0;
		double WorstReach = 0.0;
		TArray<double> LandedAt;
		double Time = 0.0;

		void Look(const AMonsterCharacter& Monster, double Dt)
		{
			Time += Dt;
			const FBodyMotion& Motion = Monster.GetBody()->GetMotion();
			const FMonsterBodyStats& Stats = Monster.GetData()->Body;
			const TArray<FGaitFoot>& Feet = Motion.GetGait().Feet;
			const FTransform Body(FRotator(0.0, Monster.GetActorRotation().Yaw, 0.0), Monster.GetFeet() / Kaiju::Metre);
			const bool bNew = Last.IsEmpty();
			Last.SetNum(Feet.Num());
			WasDown.SetNum(Feet.Num());
			bool bAnyDown = false;
			for (int32 I = 0; I < Feet.Num(); ++I)
			{
				const FVector Sole = Body.TransformPosition(KaijuRules::SoleOf(Motion.GetRig(), Stats.Legs[I], Motion.GetStance()));
				if (!bNew && Feet[I].bDown)
				{
					bAnyDown = true;
					WorstMiss = FMath::Max(WorstMiss, FVector::Dist(Sole, Feet[I].Place));
					if (WasDown[I])
					{
						WorstSlide = FMath::Max(WorstSlide, FVector::Dist(Sole, Last[I]) / Dt);
					}
					else
					{
						++Landings;
						LandedAt.Add(Time);
					}
				}
				Last[I] = Sole;
				WasDown[I] = Feet[I].bDown;
			}
			Airborne += bAnyDown || bNew ? 0.0 : Dt;
		}
	};
}

KAIJU_WORLD_TEST(FKaijuFeetTest, "Feet")

bool FKaijuFeetTest::RunTest(const FString&)
{
	for (const EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
	{
		const TCHAR* Name = Kind == EMonsterKind::Golem ? TEXT("Golem") : TEXT("Fenrir");
		KaijuTest::FArena Arena;
		if (!Arena.Start(*this))
		{
			return false;
		}
		AMonsterCharacter* Monster = Arena.Add(Kind);
		FFeetWatch Still;
		Arena.Run(3.0, [&] { Still.Look(*Monster, Arena.Step); });
		TestEqual(FString::Printf(TEXT("%s doesn't fidget while standing"), Name), Still.Landings, 0);

		struct FCase
		{
			const TCHAR* What;
			bool bSprint;
			double Seconds;
			TFunction<FVector(double)> Way;
		};
		const FCase Cases[] = {
			{ TEXT("walk"), false, 6.0, [](double) { return FVector::ForwardVector; } },
			{ TEXT("stop"), false, 3.0, [](double) { return FVector::ZeroVector; } },
			{ TEXT("run"), true, 8.0, [](double) { return FVector::ForwardVector; } },
			{ TEXT("weave"), true, 8.0, [](double T) { return FRotator(0, 60.0 * FMath::Sin(T * 1.5), 0).Vector(); } },
			{ TEXT("turn round"), false, 6.0, [](double T) { return FMath::Fmod(T, 3.0) < 1.5 ? -FVector::ForwardVector : FVector::RightVector; } },
			{ TEXT("stop again"), false, 3.0, [](double) { return FVector::ZeroVector; } },
		};
		for (const FCase& Case : Cases)
		{
			Monster->GetMonsterMovement()->SetSprint(Case.bSprint);
			FFeetWatch Feet;
			double Time = 0.0;
			Arena.Run(Case.Seconds, [&]
			{
				Feet.Look(*Monster, Arena.Step);
				Monster->AddMovementInput(Case.Way(Time));
				Time += Arena.Step;
			});
			const FString What = FString::Printf(TEXT("%s, %s"), Name, Case.What);
			AddInfo(FString::Printf(TEXT("%s: %d steps, slide %.3f m/s, miss %.3f m, off the ground %.2f s, now %.1f m/s"), *What, Feet.Landings, Feet.WorstSlide, Feet.WorstMiss, Feet.Airborne, KaijuTest::Speed(Monster)));
			TestTrue(What + TEXT(": a foot on the ground never slides"), Feet.WorstSlide < 0.05);
			TestTrue(What + TEXT(": the leg reaches the foot"), Feet.WorstMiss < 0.05);
			TestTrue(What + TEXT(": it takes steps"), Feet.Landings > 0);
			if (Kind == EMonsterKind::Golem)
			{
				TestTrue(What + TEXT(": he never leaves the ground"), Feet.Airborne < 0.001);
			}
		}
		FFeetWatch After;
		Arena.Run(2.0, [&] { After.Look(*Monster, Arena.Step); });
		TestEqual(FString::Printf(TEXT("%s comes to rest"), Name), After.Landings, 0);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuBodyFightTest, "BodyInFight")

bool FKaijuBodyFightTest::RunTest(const FString&)
{
	KaijuTest::FArena Arena;
	if (!Arena.Start(*this))
	{
		return false;
	}
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(30, 0, 0));
	int32 Shakes = 0;
	Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuEffects>()->OnShake.AddLambda([&](const FVector&, double, double) { ++Shakes; });

	/** Degrees round from straight ahead, to the right */
	const auto Fist = [&]
	{
		const FBodyMotion& Motion = Golem->GetBody()->GetMotion();
		const FVector Hand = Motion.GetStance().Joints[Motion.GetRig().Find(TEXT("hand_r"))];
		return FRotator::ClampAxis(FMath::RadiansToDegrees(FMath::Atan2(Hand.Y, Hand.X)) + 90.0) - 90.0;
	};
	Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Arena.Run(0.45);
	TestTrue(TEXT("The arm goes back before it swings"), Fist() > 130.0);
	const double Before = Fenrir->GetHealth();
	double FistAtHit = 1000.0;
	const UKaijuSpray& Spray = *Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuSpray>();
	int32 Jets = 0;
	Arena.Run(0.8, [&]
	{
		Jets = FMath::Max(Jets, Spray.Count());
		if (Fenrir->GetHealth() < Before && FistAtHit > 999.0)
		{
			FistAtHit = Fist();
		}
	});
	AddInfo(FString::Printf(TEXT("The fist was at %.0f degrees when the blow landed"), FistAtHit));
	TestTrue(TEXT("The fist is in front of him when the blow lands"), FMath::Abs(FistAtHit) < 50.0);
	TestTrue(TEXT("The blow shook the camera"), Shakes > 0);
	TestTrue(TEXT("And dust shot out of it"), Jets > 5);

	bool bFlew = false;
	double Slide = 0.0;
	Arena.Run(8.0, [&]
	{
		const FMonsterFight& Fight = Fenrir->GetMonsterMovement()->GetFight();
		bFlew |= Fight.State == EMonsterState::Launched && Fenrir->GetBody()->GetMotion().GetOnFeet() < 0.01;
		for (const FVector& Joint : Fenrir->GetBody()->GetMotion().GetStance().Joints)
		{
			Slide = FMath::Max(Slide, Joint.ContainsNaN() ? 1e9 : Joint.Size());
		}
	});
	TestTrue(TEXT("Her legs come off the ground while she flies"), bFlew);
	TestTrue(TEXT("The body stays in one piece"), Slide < 60.0);
	TestEqual(TEXT("She stands on her own feet again"), Fenrir->GetBody()->GetMotion().GetOnFeet(), 1.0, 1e-6);
	TestEqual(TEXT("And that dust is long gone"), Spray.Count(), 0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuApartTest, "KeepApart")

bool FKaijuApartTest::RunTest(const FString&)
{
	KaijuTest::FArena Arena;
	if (!Arena.Start(*this))
	{
		return false;
	}
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(-150, 0, 0));
	Fenrir->GetMonsterMovement()->SetSprint(true);
	Arena.Run(6.0, [&] { Fenrir->AddMovementInput(FVector::ForwardVector); });
	const double Between = FVector::Dist2D(Golem->GetActorLocation(), Fenrir->GetActorLocation()) / Kaiju::Metre;
	const double Touching = Golem->GetData()->Radius + Fenrir->GetData()->Radius + Fenrir->GetData()->Front;
	AddInfo(FString::Printf(TEXT("She stops %.1f m from his middle, he was pushed %.1f m"), Between, Golem->GetActorLocation().Size2D() / Kaiju::Metre));
	TestTrue(TEXT("Her head doesn't end up inside him"), Between > Touching - 1.5);
	const double Before = Golem->GetHealth();
	Fenrir->GetMonsterMovement()->Press(EStrikeClass::Light);
	Arena.Run(0.4);
	TestTrue(TEXT("She can bite him from there"), Golem->GetHealth() < Before);
	Golem->GetMonsterMovement()->SetHeading(180.0);
	Arena.Run(1.0);
	const double HerBefore = Fenrir->GetHealth();
	Golem->GetMonsterMovement()->Press(EStrikeClass::Light);
	Arena.Run(0.6);
	TestTrue(TEXT("He can punch her from there"), Fenrir->GetHealth() < HerBefore);

	// She turns on the spot beside him, so her long body swings into him.
	Golem->SetActorLocation(FVector(0, 200, 25) * Kaiju::Metre);
	Arena.Run(2.0);
	const FVector Beside = Fenrir->GetActorLocation() + Fenrir->GetActorRightVector() * 20.0 * Kaiju::Metre;
	Golem->SetActorLocation(FVector(Beside.X, Beside.Y, Golem->GetActorLocation().Z));
	Arena.Run(2.0);
	const FVector Start = Golem->GetActorLocation();
	const double Yaw = Fenrir->GetActorRotation().Yaw;
	FFeetWatch Hers, His;
	double Fastest = 0.0;
	FVector Last = Start;
	Arena.Run(3.0, [&]
	{
		Hers.Look(*Fenrir, Arena.Step);
		His.Look(*Golem, Arena.Step);
		Fastest = FMath::Max(Fastest, FVector::Dist2D(Golem->GetActorLocation(), Last) / Kaiju::Metre / Arena.Step);
		Last = Golem->GetActorLocation();
		Fenrir->AddMovementInput(FRotator(0, Yaw + 90.0, 0).Vector());
	});
	AddInfo(FString::Printf(TEXT("She shoved him %.1f m at up to %.1f m/s; feet slid %.3f and %.3f m/s"), FVector::Dist2D(Start, Last) / Kaiju::Metre, Fastest, Hers.WorstSlide, His.WorstSlide));
	TestTrue(TEXT("She shoves him"), FVector::Dist2D(Start, Last) > 1.0 * Kaiju::Metre);
	TestTrue(TEXT("But the heavier one gives way slowly"), Fastest < 12.0);
	TestTrue(TEXT("No foot slides while they are pushed"), Hers.WorstSlide < 0.05 && His.WorstSlide < 0.05);
	return true;
}

KAIJU_WORLD_TEST(FKaijuBodyLandingTest, "BodyLanding")

bool FKaijuBodyLandingTest::RunTest(const FString&)
{
	const FMonsterRig Rig = KaijuRoster::GolemRig();
	const FMonsterBodyStats Stats = KaijuRoster::GolemBody();
	const FMonsterFightStats FightStats = KaijuRoster::GolemFight();
	const auto Flat = [](const FVector&) { return 0.0; };
	constexpr double Dt = 1.0 / 60.0;
	for (const bool bRisesAtOnce : { false, true })
	{
		FBodyInput Input;
		FBodyMotion Motion;
		Motion.Start(Rig, Stats, Input);
		FMonsterFight Fight;
		FBodyEvents Events;
		Motion.Step(Stats, FightStats, Fight, Input, Flat, Dt, Events);
		const int32 Head = Rig.Find(TEXT("head"));
		double Jump = 0.0;
		const auto Go = [&]
		{
			const FVector Before = Motion.GetStance().Joints[Head];
			Motion.Step(Stats, FightStats, Fight, Input, Flat, Dt, Events);
			Jump = FMath::Max(Jump, FVector::Dist(Before, Motion.GetStance().Joints[Head]));
		};
		Fight.State = EMonsterState::Launched;
		Fight.bTouchedDown = false;
		Input.bOnGround = false;
		Input.Velocity = FVector(20, 0, -5);
		for (int32 I = 0; I < 40; ++I)
		{
			Go();
		}
		TestFalse(TEXT("It hasn't come down yet"), Events.bCameDown);
		// A wall turned it aside, then it lands.
		Input.Velocity = FVector(0, 10, 0);
		Input.bOnGround = true;
		Fight.bTouchedDown = true;
		if (bRisesAtOnce)
		{
			Fight.State = EMonsterState::GettingUp;
			Fight.StateTime = FightStats.GetUpTime;
		}
		Jump = 0.0;
		Go();
		TestTrue(TEXT("Coming down is noticed"), Events.bCameDown);
		TestTrue(FString::Printf(TEXT("The body doesn't snap round when it lands: %.1f m"), Jump), Jump < 4.0);
	}
	return true;
}

#endif
