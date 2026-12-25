#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Bot/KaijuBotController.h"
#include "Engine/GameInstance.h"
#include "Match/TestCity.h"
#include "Player/KaijuPads.h"

using namespace KaijuTest;

namespace
{
	TArray<UBuildingData*> PlainBlocks()
	{
		return { UBuildingData::MakeBlock(EBuildingClass::Weak, FVector2D(34, 44), 30.0, 6.0), UBuildingData::MakeBlock(EBuildingClass::Medium, FVector2D(34, 44), 90.0, 12.0) };
	}
}

KAIJU_WORLD_TEST(FBotFightTest, "BotFight")
bool FBotFightTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this))
	{
		return false;
	}
	KaijuTestCity::Build(*Arena.Wrapper.GetTestWorld(), PlainBlocks(), 3, 3, 7);
	AMonsterCharacter* Monsters[2] = { Arena.Add(EMonsterKind::Golem, FVector(-90, 0, 0)), Arena.Add(EMonsterKind::Fenrir, FVector(90, 0, 0)) };
	AKaijuBotController* Bots[2];
	double Walked[2] = { 0.0, 0.0 };
	int32 Moves[2] = { 0, 0 };
	for (int32 I = 0; I < 2; ++I)
	{
		Bots[I] = AKaijuBotController::Take(*Monsters[I], EBotLevel::Normal, 11 + I);
		if (!TestNotNull(TEXT("A bot"), Bots[I]))
		{
			return false;
		}
		Monsters[I]->GetMonsterMovement()->OnMove.AddLambda([&Moves, I](EMonsterMove, EMoveNews News) { Moves[I] += News == EMoveNews::Goes ? 1 : 0; });
	}
	Arena.Run(60.0, [&]
	{
		for (int32 I = 0; I < 2; ++I)
		{
			Walked[I] += Speed(Monsters[I]) * Arena.Frame;
		}
	});
	for (int32 I = 0; I < 2; ++I)
	{
		const FString Who = I == 0 ? TEXT("Golem") : TEXT("Fenrir");
		TestTrue(Who + TEXT(" goes places"), Walked[I] > 150.0);
		TestTrue(Who + TEXT(" makes its moves"), Moves[I] >= 5);
		TestTrue(Who + TEXT(" is hurt by its rival"), Monsters[I]->GetHealthShare() < 0.99);
		TestTrue(FString::Printf(TEXT("%s is never stuck for more than 4 s, longest was %.1f s"), *Who, Bots[I]->GetLongestStuck()), Bots[I]->GetLongestStuck() < 4.0);
	}
	return true;
}

KAIJU_WORLD_TEST(FBotGripTest, "BotGrips")
bool FBotGripTest::RunTest(const FString&)
{
	// Once he has her in his hands he throws her, however good the computer is at struggling free.
	for (const EBotLevel Level : { EBotLevel::Easy, EBotLevel::Normal, EBotLevel::Hard })
	{
		for (const float Rate : { 30.f, 60.f })
		{
			FArena Arena;
			Arena.Frame = 1.f / Rate;
			if (!Arena.Start(*this)) { return false; }
			AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
			AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(28, 0, 0));
			int32 Throws = 0;
			Golem->GetMonsterMovement()->OnMove.AddLambda([&](EMonsterMove, EMoveNews News) { Throws += News == EMoveNews::Throws ? 1 : 0; });
			Golem->GetMonsterMovement()->PressMove(EMonsterMove::Grab);
			Golem->GetMonsterMovement()->ReleaseMove(EMonsterMove::Grab);
			Arena.TimeUntil([&] { return Fenrir->GetMonsterMovement()->GetFight().State == EMonsterState::Held; }, [] {});
			AKaijuBotController::Take(*Fenrir, Level, 3);
			Arena.Run(1.5);
			TestEqual(FString::Printf(TEXT("Level %d, %.0f fps: she is thrown"), (int32)Level, Rate), Throws, 1);
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FBotBraceTest, "BotBraces")
bool FBotBraceTest::RunTest(const FString&)
{
	// She runs at him from afar, and rams him or leaps. If he answers that at all, his feet are planted by the time she hits.
	int32 Guards = 0;
	for (const EMonsterMove Move : { EMonsterMove::Heavy, EMonsterMove::Signature })
	{
		for (int32 Seed = 0; Seed < 12; ++Seed)
		{
			const EBotLevel Level = Seed % 2 ? EBotLevel::Normal : EBotLevel::Hard;
			FArena Arena;
			Arena.Frame = Seed % 4 < 2 ? 1.f / 30.f : 1.f / 60.f;
			if (!Arena.Start(*this)) { return false; }
			AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
			AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(190, 0, 0));
			AKaijuBotController::Take(*Golem, Level, Seed);
			Arena.Run(1.5);
			bool bGuards = false;
			Golem->GetMonsterMovement()->OnMove.AddLambda([&](EMonsterMove What, EMoveNews News) { bGuards |= What == EMonsterMove::Guard && News == EMoveNews::Begins; });
			const double Before = Golem->GetHealthShare();
			Fenrir->GetMonsterMovement()->SetSprint(true);
			Arena.TimeUntil([&] { return Golem->GetHealthShare() < Before; }, [&]
			{
				const FVector To = Golem->GetActorLocation() - Fenrir->GetActorLocation();
				Fenrir->AddMovementInput(To.GetSafeNormal2D());
				if (To.Size2D() / Kaiju::Metre < 72.0)
				{
					Fenrir->GetMonsterMovement()->PressMove(Move);
				}
			});
			const double Lost = (Before - Golem->GetHealthShare()) * Golem->GetData()->Health;
			TestTrue(TEXT("She gets there"), Lost > 0.0);
			if (bGuards)
			{
				++Guards;
				TestTrue(FString::Printf(TEXT("Move %d, level %d, %.0f fps: he has braced in time, and lost %.0f"), (int32)Move, (int32)Level, 1.f / Arena.Frame, Lost), Lost < 50.0);
			}
		}
	}
	TestTrue(FString::Printf(TEXT("He answers often enough to tell, %d times"), Guards), Guards >= 8);
	return true;
}

KAIJU_WORLD_TEST(FBotMapTest, "BotMap")
bool FBotMapTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this))
	{
		return false;
	}
	// A long wall across the way, with a gap at one end only.
	for (int32 I = 0; I < 6; ++I)
	{
		Put(Arena, EBuildingClass::Strong, FVector(0, -100 + I * 40, 0), 100.0, FVector2D(30, 42));
	}
	Arena.Add(EMonsterKind::Golem, FVector(-120, 0, 0));
	FBotMap Map;
	Map.Survey(*Arena.Wrapper.GetTestWorld(), FBotWalker());
	const FVector2D From(-100, 0), To(70, 0);
	TestFalse(TEXT("No straight way through a wall"), Map.IsClear(From, To, false));
	TArray<FVector2D> Way;
	TestTrue(TEXT("But a way round it"), Map.FindWay(From, To, Way));
	TestTrue(TEXT("With a corner or two, not a hundred"), Way.Num() >= 2 && Way.Num() < 12);
	FVector2D Last = From;
	double Length = 0.0;
	for (const FVector2D& Corner : Way)
	{
		TestTrue(TEXT("Every part of it is clear"), Map.IsClear(Last, Corner, false));
		Length += FVector2D::Distance(Last, Corner);
		Last = Corner;
	}
	TestTrue(TEXT("It ends where it should"), FVector2D::Distance(Last, To) < 10.0);
	TestTrue(TEXT("And is no detour round the world"), Length > 200.0 && Length < 420.0);
	TestFalse(TEXT("Inside a building is no place to be"), Map.IsFree(FVector2D(0, 20)));
	TestTrue(TEXT("Beside it is"), Map.IsFree(Map.NearestFree(FVector2D(0, 20))));
	const FVector2D Leaning(-25, 0);
	TestTrue(TEXT("Leaning against it, there is no room towards it"), Map.RoomTowards(Leaning, FVector2D(1, 0), 45.0) < 10.0);
	TestEqual(TEXT("But along it"), Map.RoomTowards(Leaning, FVector2D(0, 1), 45.0), 45.0);
	TestEqual(TEXT("And away from it"), Map.RoomTowards(Leaning, FVector2D(-1, 0), 45.0), 45.0);
	return true;
}

KAIJU_WORLD_TEST(FPadsTest, "Controllers")
bool FPadsTest::RunTest(const FString&)
{
	const FInputDeviceId One = FInputDeviceId::CreateFromInternalId(910), Two = FInputDeviceId::CreateFromInternalId(911), Three = FInputDeviceId::CreateFromInternalId(912);
	const FKey Button = EKeys::Gamepad_FaceButton_Bottom;
	{
		FKaijuPads Pads;
		TestEqual(TEXT("Alone, every controller is the first player's"), Pads.PlayerOf(Two, Button), 0);
		Pads.Hear(One, Button, true);
		Pads.Hear(Two, Button, false);
		TestTrue(TEXT("Another one joins"), Pads.Join(Two));
		TestEqual(TEXT("And drives the second player"), Pads.PlayerOf(Two, Button), 1);
		TestEqual(TEXT("The first one still drives the first"), Pads.PlayerOf(One, Button), 0);
		TestEqual(TEXT("So does the keyboard"), Pads.PlayerOf(One, EKeys::W), 0);
		Pads.ForgetSecond();
		TestEqual(TEXT("Back to one player"), Pads.PlayerOf(Two, Button), 0);
	}
	{
		// As it happens in the menu: every press is heard first, and only then taken as joining.
		FKaijuPads Pads;
		Pads.Hear(One, Button, true);
		Pads.SetJoining(true);
		Pads.Hear(Two, Button, true);
		TestTrue(TEXT("The press that joins doesn't make it the first player's"), Pads.Join(Two));
		Pads.SetJoining(false);
		TestEqual(TEXT("The second controller drives the second player"), Pads.PlayerOf(Two, Button), 1);
		TestEqual(TEXT("The first one the first"), Pads.PlayerOf(One, Button), 0);
	}
	{
		FKaijuPads Pads;
		Pads.Hear(Two, Button, true);
		Pads.Hear(One, Button, true);
		Pads.SetJoining(true);
		Pads.Hear(One, Button, true);
		TestFalse(TEXT("The first player's own controller doesn't join while there is another"), Pads.Join(One));
	}
	const auto Plug = [](FKaijuPads& Pads, FInputDeviceId Device, bool bIn)
	{
		Pads.OnConnection(bIn ? EInputDeviceConnectionState::Connected : EInputDeviceConnectionState::Disconnected, PLATFORMUSERID_NONE, Device);
	};
	{
		// The second player's cable comes out.
		FKaijuPads Pads;
		Pads.Hear(One, Button, true);
		Pads.Hear(Two, Button, false);
		Pads.Join(Two);
		Plug(Pads, Two, false);
		TestEqual(TEXT("The second player's controller is missed"), Pads.GetMissing(), 1);
		Pads.Hear(One, Button, true);
		TestTrue(TEXT("The first player's is still theirs, so it doesn't take its place"), Pads.IsFirst(One));
		Pads.Hear(Three, Button, true);
		TestFalse(TEXT("A third one may"), Pads.IsFirst(Three));
		Plug(Pads, Two, true);
		TestEqual(TEXT("Back again"), Pads.GetMissing(), INDEX_NONE);
		TestEqual(TEXT("With the same player"), Pads.PlayerOf(Two, Button), 1);

		// And stays out: they go on without it, until another one is plugged in.
		Plug(Pads, Two, false);
		Pads.ForgetMissing();
		TestEqual(TEXT("They go on without it"), Pads.GetMissing(), INDEX_NONE);
		Plug(Pads, Three, true);
		TestEqual(TEXT("A new controller brings the question back"), Pads.GetMissing(), 1);
		Pads.Hear(Three, Button, true);
		TestTrue(TEXT("It joins"), Pads.Join(Three));
		TestEqual(TEXT("Nobody misses anything then"), Pads.GetMissing(), INDEX_NONE);
		TestEqual(TEXT("It drives the second player"), Pads.PlayerOf(Three, Button), 1);
		TestEqual(TEXT("And the first one the first, all the time"), Pads.PlayerOf(One, Button), 0);
	}
	{
		// Both cables come out at once, as from a hub.
		FKaijuPads Pads;
		Pads.Hear(One, Button, true);
		Pads.Join(Two);
		Plug(Pads, One, false);
		Plug(Pads, Two, false);
		Plug(Pads, Two, true);
		TestEqual(TEXT("The first player's is still missed"), Pads.GetMissing(), 0);
		Plug(Pads, One, true);
		TestEqual(TEXT("Until it is back, too"), Pads.GetMissing(), INDEX_NONE);
	}
	{
		FKaijuPads Pads;
		Pads.Hear(One, Button, true);
		Plug(Pads, One, false);
		Pads.Hear(One, EKeys::Mouse2D, true);
		TestEqual(TEXT("A mouse that was only touched is no controller"), Pads.GetMissing(), 0);
		Plug(Pads, One, true);
		TestEqual(TEXT("And doesn't keep it from being found again"), Pads.GetMissing(), INDEX_NONE);
		Plug(Pads, One, false);
		Pads.Hear(One, EKeys::W, true);
		TestEqual(TEXT("But whoever plays on with the keyboard misses nothing"), Pads.GetMissing(), INDEX_NONE);
	}
	FKaijuPads Pads;
	Pads.Hear(One, Button, true);
	TestTrue(TEXT("The only controller can be the second player's"), Pads.Join(One));
	TestEqual(TEXT("It drives the second player then"), Pads.PlayerOf(One, Button), 1);
	TestTrue(TEXT("And the first has the keyboard"), Pads.DeviceOf(0) == EKaijuDevice::Keyboard);
	return true;
}

#endif
