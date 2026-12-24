#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Components/CapsuleComponent.h"
#include "City/RubblePile.h"

using namespace KaijuTest;

namespace
{
	/** Two monsters among buildings, and somebody at each of them who presses whatever comes to mind. */
	struct FMash
	{
		static constexpr double LongestState = 9.0;
		static constexpr double Block = 62.0;

		struct FPlayer
		{
			AMonsterCharacter* Monster = nullptr;
			FVector Stick = FVector::ZeroVector;
			double Next = 0.0;
			EMonsterState State = EMonsterState::Free;
			double StrikeTime = 0.0;
			double InState = 0.0;
			double Walled = 0.0;
			double Apart = 0.0;
			TArray<int32> Moves;
		};

		FAutomationTestBase& Test;
		FArena Arena;
		FRandomStream Random;
		TArray<FPlayer> Players;
		double Time = 0.0;
		int32 Broken = 0;
		TSet<int32> Seen;

		explicit FMash(FAutomationTestBase& InTest, int32 Seed) : Test(InTest), Random(Seed) {}

		bool Start()
		{
			if (!Arena.Start(Test))
			{
				return false;
			}
			for (int32 X = -4; X <= 4; ++X)
			{
				for (int32 Y = -4; Y <= 4; ++Y)
				{
					// A street in the middle, weak ones most often.
					const int32 Kind = Random.RandRange(0, 5);
					if (Y != 0)
					{
						Put(Arena, Kind < 3 ? EBuildingClass::Weak : Kind < 5 ? EBuildingClass::Medium : EBuildingClass::Strong, FVector(X * Block, Y * Block, 0), 0.0, FVector2D(30, 34));
					}
				}
			}
			Players.SetNum(2);
			Players[0].Monster = Arena.Add(EMonsterKind::Golem, FVector(-60, 0, 0));
			Players[1].Monster = Arena.Add(EMonsterKind::Fenrir, FVector(60, 0, 0));
			return true;
		}

		void Expect(bool bGood, const FPlayer& Player, const TCHAR* What)
		{
			if (!bGood && ++Broken <= 8)
			{
				const UMonsterMovementComponent& Legs = *Player.Monster->GetMonsterMovement();
				Test.AddError(FString::Printf(TEXT("%.2f s, %s: %s (state %d, move %d, strike time %.2f, mode %d, at %s, moving %s)"), Time, (&Player == &Players[0]) ? TEXT("Golem") : TEXT("Fenrir"),
					What, (int32)Legs.GetFight().State, (int32)Legs.GetFight().Move, Legs.GetFight().StrikeTime, (int32)Legs.MovementMode, *(Player.Monster->GetFeet() / Kaiju::Metre).ToCompactString(), *(Legs.Velocity / Kaiju::Metre).ToCompactString()));
			}
		}

		void Decide(FPlayer& Player, const AMonsterCharacter* Rival)
		{
			UMonsterMovementComponent& Legs = *Player.Monster->GetMonsterMovement();
			const FVector ToRival = (Rival->GetActorLocation() - Player.Monster->GetActorLocation()).GetSafeNormal2D();
			const double Turn = Random.FRandRange(-180.0, 180.0) * (Random.FRand() < 0.6 ? 0.15 : 1.0);
			Player.Stick = Random.FRand() < 0.12 ? FVector::ZeroVector : ToRival.RotateAngleAxis(Turn, FVector::UpVector);
			Legs.SetSprint(Random.FRand() < 0.7);
			for (int32 Move = 0; Move < MonsterMoves; ++Move)
			{
				if (Random.FRand() < 0.5)
				{
					Legs.ReleaseMove((EMonsterMove)Move);
				}
			}
			if (Random.FRand() < 0.75)
			{
				const int32 Move = Random.RandRange(0, MonsterMoves - 1);
				Legs.PressMove((EMonsterMove)Move);
			}
			const double Chance = Random.FRand();
			if (Chance < 0.03) { Player.Monster->SetUltimate(1.0); }
			else if (Chance < 0.04) { Legs.SetHalted(true); }
			else if (Chance < 0.05) { Player.Monster->Fall(); }
			if (Chance > 0.1 && Legs.IsHalted()) { Legs.SetHalted(false); }
			if (Chance > 0.3 && Legs.GetFight().State == EMonsterState::Fallen) { Player.Monster->Rise(0.5); }
			if (Player.Monster->GetHealthShare() < 0.2 && Legs.GetFight().State != EMonsterState::Fallen) { Player.Monster->Heal(5000.0); }
		}

		/** Metres it is inside the walls of something that stands */
		double DepthInWalls(const AMonsterCharacter* Monster)
		{
			const FVector2D At = FVector2D(Monster->GetFeet()) / Kaiju::Metre;
			double Deepest = 0.0;
			for (const ADestructibleBuilding* Building : City(Arena).GetBuildings())
			{
				if (Building->IsStanding())
				{
					const FVector2D Local = Building->GetFootprint().ToLocal(At);
					Deepest = FMath::Max(Deepest, FMath::Min(Building->GetFootprint().Half.X - FMath::Abs(Local.X), Building->GetFootprint().Half.Y - FMath::Abs(Local.Y)));
				}
			}
			return Deepest;
		}

		void Check(FPlayer& Player)
		{
			AMonsterCharacter* Monster = Player.Monster;
			const UMonsterMovementComponent& Legs = *Monster->GetMonsterMovement();
			const FMonsterFight& Fight = Legs.GetFight();
			const FVector Feet = Monster->GetFeet() / Kaiju::Metre;
			Expect(!Monster->GetActorLocation().ContainsNaN() && !Legs.Velocity.ContainsNaN(), Player, TEXT("not a number"));
			Expect(Feet.Z > -0.5 && Feet.Z < 260.0, Player, TEXT("under the ground or far above it"));
			Expect(Legs.Velocity.Size() / Kaiju::Metre < 260.0, Player, TEXT("impossibly fast"));
			Expect(Monster->GetCapsuleComponent()->GetCollisionEnabled() == ECollisionEnabled::QueryAndPhysics, Player, TEXT("no collision"));
			Expect(Monster->GetHealth() >= 0.0 && Monster->GetHealthShare() <= 1.0 && Monster->GetUltimate() >= 0.0 && Monster->GetUltimate() <= 1.0, Player, TEXT("health or meter out of range"));
			Expect(Legs.MovementMode == MOVE_Walking || Legs.MovementMode == MOVE_Falling || Fight.State == EMonsterState::Held, Player, TEXT("neither walks nor falls"));

			// Whatever it does, it is over some time. Only a brace may go on, and lying beaten.
			const bool bSame = Fight.State == Player.State && Fight.StrikeTime >= Player.StrikeTime;
			Player.InState = bSame ? Player.InState + Arena.Frame : 0.0;
			Player.State = Fight.State;
			Player.StrikeTime = Fight.StrikeTime;
			const bool bMayLast = Fight.State == EMonsterState::Free || Fight.State == EMonsterState::Fallen || (Fight.State == EMonsterState::Acting && Fight.IsPressed(EMonsterMove::Guard));
			Expect(bMayLast || Player.InState < LongestState, Player, TEXT("stuck in one state"));

			const bool bStands = Fight.State == EMonsterState::Free && Legs.IsMovingOnGround();
			Player.Walled = bStands && DepthInWalls(Monster) > 2.0 ? Player.Walled + Arena.Frame : 0.0;
			Expect(Player.Walled < 2.5, Player, TEXT("stays inside a building"));
			const AMonsterCharacter* Rival = Players[&Player == &Players[0] ? 1 : 0].Monster;
			const bool bGhost = Monster->GetCapsuleComponent()->GetMoveIgnoreActors().Contains(Rival) && !Legs.GetRival() && !Legs.GetHolder() && FVector::Dist2D(Monster->GetFeet(), Rival->GetFeet()) > 25.0 * Kaiju::Metre;
			Player.Apart = bGhost ? Player.Apart + Arena.Frame : 0.0;
			Expect(Player.Apart < 0.5, Player, TEXT("still passes through its rival"));
			if (Player.InState == 0.0 && (Fight.State == EMonsterState::Attacking || Fight.State == EMonsterState::Acting))
			{
				Seen.Add((int32)Fight.Move + (&Player == &Players[0] ? 0 : MonsterMoves));
			}
		}

		void Run(double Seconds)
		{
			Arena.Run(Seconds, [&]
			{
				Time += Arena.Frame;
				for (int32 I = 0; I < 2; ++I)
				{
					FPlayer& Player = Players[I];
					if (Time >= Player.Next)
					{
						Player.Next = Time + Random.FRandRange(0.05, 0.6);
						Decide(Player, Players[1 - I].Monster);
					}
					Player.Monster->AddMovementInput(Player.Stick);
				}
				for (FPlayer& Player : Players)
				{
					Check(Player);
				}
			});
		}

		/** Hands off: both have to come to rest, and be able to walk. */
		void Settle()
		{
			for (FPlayer& Player : Players)
			{
				Player.Monster->GetMonsterMovement()->ReleaseAll();
				Player.Monster->GetMonsterMovement()->SetHalted(false);
				Player.Monster->GetMonsterMovement()->SetSprint(false);
				if (Player.State == EMonsterState::Fallen) { Player.Monster->Rise(0.5); }
			}
			Arena.Run(14.0, [&] { for (FPlayer& Player : Players) { Check(Player); } });
			for (FPlayer& Player : Players)
			{
				Expect(Player.State == EMonsterState::Free && Player.Monster->GetMonsterMovement()->IsMovingOnGround(), Player, TEXT("doesn't come to rest"));
				double Furthest = 0.0;
				for (const FVector& Way : { FVector(1, 0, 0), FVector(0, 1, 0), FVector(-1, 0, 0), FVector(0, -1, 0) })
				{
					const FVector From = Player.Monster->GetFeet();
					Arena.Run(3.0, [&] { Player.Monster->AddMovementInput(Way); });
					Furthest = FMath::Max(Furthest, FVector::Dist2D(From, Player.Monster->GetFeet()) / Kaiju::Metre);
				}
				Expect(Furthest > 8.0, Player, TEXT("can't walk anywhere"));
			}
		}
	};
}

KAIJU_WORLD_TEST(FKaijuMashTest, "Mash")

bool FKaijuMashTest::RunTest(const FString&)
{
	for (const int32 Rate : { 30, 60 })
	{
		for (const int32 Seed : { 11, 12, 13 })
		{
			FMash Mash(*this, Seed);
			Mash.Arena.Frame = 1.f / Rate;
			if (!Mash.Start()) { return false; }
			Mash.Run(75.0);
			Mash.Settle();
			int32 Down = 0;
			for (const ADestructibleBuilding* Building : City(Mash.Arena).GetBuildings()) { Down += !Building->IsStanding(); }
			AddInfo(FString::Printf(TEXT("%d fps, seed %d: %d of 14 moves used, %d of 72 buildings down, %d broken rules"), Rate, Seed, Mash.Seen.Num(), Down, Mash.Broken));
			TestTrue(TEXT("Nearly every move was tried"), Mash.Seen.Num() >= 12);
		}
	}
	return true;
}

#endif
