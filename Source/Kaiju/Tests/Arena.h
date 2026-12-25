#pragma once

#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Components/BoxComponent.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/WorldSettings.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Tests/AutomationCommon.h"

#define KAIJU_WORLD_TEST(Class, Name) IMPLEMENT_SIMPLE_AUTOMATION_TEST(Class, "Kaiju.World." Name, EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

namespace KaijuTest
{
	/** A bare world with a floor, stepped by hand, at 60 frames per second unless a test asks for something else. */
	struct FArena
	{
		static constexpr float Step = 1.f / 60.f;
		float Frame = Step;
		FTestWorldWrapper Wrapper;

		bool Start(FAutomationTestBase& Test)
		{
			bool bReady = Wrapper.CreateTestWorld(EWorldType::Game);
			if (bReady)
			{
				Wrapper.GetTestWorld()->GetWorldSettings()->DefaultGameMode = AGameModeBase::StaticClass();
				bReady = Wrapper.BeginPlayInTestWorld();
			}
			if (!bReady)
			{
				Wrapper.ForwardErrorMessages(&Test);
				return false;
			}
			AddBox(FVector(0, 0, -5), FVector(4000, 4000, 10), ECC_WorldStatic);
			return true;
		}

		/** Metres */
		AActor* AddBox(const FVector& Center, const FVector& Size, ECollisionChannel Type)
		{
			AActor* Actor = Wrapper.GetTestWorld()->SpawnActor<AActor>();
			UBoxComponent* Box = NewObject<UBoxComponent>(Actor);
			Box->SetBoxExtent(Size * 0.5 * Kaiju::Metre);
			Box->SetCollisionProfileName(TEXT("BlockAll"));
			Box->SetCollisionObjectType(Type);
			Actor->SetRootComponent(Box);
			Box->SetWorldLocation(Center * Kaiju::Metre);
			Box->RegisterComponent();
			return Actor;
		}

		AMonsterCharacter* Add(EMonsterKind Kind, const FVector& Feet = FVector::ZeroVector)
		{
			AMonsterCharacter* Monster = AMonsterCharacter::SpawnStanding(*Wrapper.GetTestWorld(), *UMonsterData::MakeStarting(Kind), Feet * Kaiju::Metre, 0.0);
			Run(0.5);
			return Monster;
		}

		void Run(double Seconds, TFunctionRef<void()> EachStep = [] {})
		{
			for (int32 I = FMath::RoundToInt(Seconds / Frame); I > 0; --I)
			{
				EachStep();
				Wrapper.TickTestWorld(Frame);
			}
		}

		double TimeUntil(TFunctionRef<bool()> Done, TFunctionRef<void()> EachStep)
		{
			double Time = 0.0;
			while (!Done() && Time < 20.0)
			{
				Run(Frame, EachStep);
				Time += Frame;
			}
			return Time;
		}
	};

	inline double Speed(const AMonsterCharacter* Monster) { return Monster->GetVelocity().Size2D() / Kaiju::Metre; }
}

#endif
