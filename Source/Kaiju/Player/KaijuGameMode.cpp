#include "Player/KaijuGameMode.h"
#include "Bot/KaijuBotController.h"
#include "ContentStreaming.h"
#include "Engine/GameInstance.h"
#include "Engine/LocalPlayer.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerStart.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformMisc.h"
#include "Kaiju.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/TestCity.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterMovementComponent.h"
#include "Player/KaijuHUD.h"
#include "Player/KaijuPlayerController.h"
#include "Player/KaijuViewport.h"
#include "TimerManager.h"

namespace
{
	constexpr int32 MonsterCount = 2;
	/** Two computers that can't finish each other are stopped here, in seconds. */
	constexpr float LongestBotFight = 900.f;
	/** Seconds. On a slow disk the fight starts anyway. */
	constexpr float LongestWait = 3.f;

	FString KindName(EMonsterKind Kind)
	{
		return StaticEnum<EMonsterKind>()->GetNameStringByValue((int64)Kind);
	}

	FString LevelName(EBotLevel Level)
	{
		return StaticEnum<EBotLevel>()->GetNameStringByValue((int64)Level);
	}
}

AKaijuGameMode::AKaijuGameMode()
{
	DefaultPawnClass = AMonsterCharacter::StaticClass();
	PlayerControllerClass = AKaijuPlayerController::StaticClass();
	HUDClass = AKaijuHUD::StaticClass();
}

void AKaijuGameMode::InitGame(const FString& MapName, const FString& Options, FString& ErrorMessage)
{
	Super::InitGame(MapName, Options, ErrorMessage);
	if (UKaijuSession* Session = GetGameInstance()->GetSubsystem<UKaijuSession>())
	{
		Start = Session->DecideStart(Options);
	}
}

void AKaijuGameMode::HandleStartingNewPlayer_Implementation(APlayerController* NewPlayer)
{
	// Before a match nobody has a monster yet.
	if (Start == EKaijuStart::FreePlay)
	{
		Super::HandleStartingNewPlayer_Implementation(NewPlayer);
	}
}

void AKaijuGameMode::StartPlay()
{
	if (FParse::Param(FCommandLine::Get(), TEXT("KaijuTestCity")))
	{
		KaijuTestCity::Build(*GetWorld(), KaijuTestCity::FindTypes(), 4, 6, 7);
	}
	Super::StartPlay();
	// Whoever has no player yet still stands in the arena, to be hit and to be compared with.
	while (MonstersSpawned < MonsterCount)
	{
		const EMonsterKind Kind = (EMonsterKind)MonstersSpawned;
		const AActor* Where = FindStart(Kind);
		if (!Where || !SpawnMonster(Kind, Where->GetActorTransform()))
		{
			UE_LOG(LogKaiju, Warning, TEXT("No place for %s in this map"), *KindName(Kind));
			return;
		}
	}

	WaitForTextures();

	UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	Match->OnMatchEvent.AddUObject(this, &AKaijuGameMode::Hear);
	UKaijuViewport* Screen = UKaijuViewport::Of(this);
	if (Screen)
	{
		Screen->ApplySettings();
	}
	if (Start == EKaijuStart::Fight && !(Screen && NeedsSecond(*Screen)))
	{
		StartFight();
	}
	else if (Start != EKaijuStart::FreePlay && Screen)
	{
		Match->Halt(true);
		Screen->GetMenu().Open(Start == EKaijuStart::Title ? EMenuPage::Title : Start == EKaijuStart::Fight ? EMenuPage::Join : EMenuPage::Choose);
	}
}

void AKaijuGameMode::WaitForTextures() const
{
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		// 0 stands for always: they are never far away.
		It->PrestreamTextures(0.f, true);
	}
	const double Before = FPlatformTime::Seconds();
	const int32 Missing = IStreamingManager::Get().StreamAllResources(LongestWait);
	UE_LOG(LogKaiju, Log, TEXT("Textures were ready after %.2f s, %d are missing"), FPlatformTime::Seconds() - Before, Missing);
}

bool AKaijuGameMode::NeedsSecond(UKaijuViewport& Screen) const
{
	const UKaijuSession& Session = *GetGameInstance()->GetSubsystem<UKaijuSession>();
	// Straight into a fight of two, nobody has said yet which controller is whose. In pictures and tests nobody could.
	return !Session.AreBots() && Session.GetChoice().Opponent == EKaijuOpponent::SecondPlayer && !Screen.GetPads().HasSecond() && !FApp::IsUnattended();
}

void AKaijuGameMode::StartFight()
{
	UKaijuSession& Session = *GetGameInstance()->GetSubsystem<UKaijuSession>();
	UKaijuMatchSubsystem& Match = *GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	UKaijuViewport* Screen = UKaijuViewport::Of(this);
	AMonsterCharacter* Monsters[2] = { Match.GetMonster(EMonsterKind::Golem), Match.GetMonster(EMonsterKind::Fenrir) };
	APlayerController* First = GetGameInstance()->GetFirstLocalPlayerController(GetWorld());
	if (!Monsters[0] || !Monsters[1])
	{
		return;
	}
	if (Session.AreBots())
	{
		for (int32 I = 0; I < 2; ++I)
		{
			AKaijuBotController::Take(*Monsters[I], Session.BotLevel((EMonsterKind)I), Session.GetSeed() * 2 + I);
		}
		if (First)
		{
			First->SetViewTarget(Monsters[0]);
		}
		FTimerHandle Enough;
		GetWorldTimerManager().SetTimer(Enough, this, &AKaijuGameMode::EndOfBots, LongestBotFight, false);
	}
	else
	{
		const FKaijuChoice& Choice = Session.GetChoice();
		AMonsterCharacter* Mine = Monsters[(int32)Choice.Monster];
		AMonsterCharacter* Other = Monsters[1 - (int32)Choice.Monster];
		if (First)
		{
			First->Possess(Mine);
		}
		if (Choice.Opponent == EKaijuOpponent::SecondPlayer)
		{
			ULocalPlayer* Second = GetGameInstance()->GetLocalPlayerByIndex(1);
			if (!Second)
			{
				FString Error;
				Second = GetGameInstance()->CreateLocalPlayer(FPlatformUserId::CreateFromInternalId(1), Error, true);
				if (!Second)
				{
					UE_LOG(LogKaiju, Error, TEXT("No second player: %s"), *Error);
				}
			}
			if (Second && Second->PlayerController)
			{
				Second->PlayerController->Possess(Other);
			}
		}
		else
		{
			AKaijuBotController::Take(*Other, Choice.Level, (int32)(FPlatformTime::Cycles64() & 0xffff));
			if (Screen)
			{
				// Every controller is the first player's again.
				Screen->GetPads().ForgetSecond();
			}
		}
	}
	for (FConstPlayerControllerIterator It = GetWorld()->GetPlayerControllerIterator(); It; ++It)
	{
		AKaijuPlayerController* Player = Cast<AKaijuPlayerController>(It->Get());
		if (const AMonsterCharacter* Rival = Player ? Match.RivalOf(Cast<AMonsterCharacter>(Player->GetViewTarget())) : nullptr)
		{
			Player->LookAt(*Rival);
		}
	}
	if (Screen)
	{
		Screen->ApplySettings();
		Screen->SetInMenu(false, false);
	}
	bWritten = false;
	Match.Begin();
}

void AKaijuGameMode::Hear(EMatchEvent What, const AMonsterCharacter* Who)
{
	UKaijuSession& Session = *GetGameInstance()->GetSubsystem<UKaijuSession>();
	if (What == EMatchEvent::Decided)
	{
		Write();
		bWritten = true;
		if (Session.AreBots())
		{
			EndOfBots();
			return;
		}
		++Session.GetSave().Fights;
		Session.Store();
	}
	else if (What == EMatchEvent::ResultShown && !Session.AreBots())
	{
		if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
		{
			Screen->GetMenu().Open(EMenuPage::Result);
		}
	}
}

void AKaijuGameMode::EndOfBots()
{
	if (!bWritten)
	{
		Write();
	}
	UKaijuSession& Session = *GetGameInstance()->GetSubsystem<UKaijuSession>();
	if (Session.CountFight())
	{
		FPlatformMisc::RequestExit(false);
	}
	else
	{
		Session.FightAgain();
	}
}

void AKaijuGameMode::Write() const
{
	const UKaijuSession& Session = *GetGameInstance()->GetSubsystem<UKaijuSession>();
	const UKaijuMatchSubsystem& Match = *GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	const FMatch& Now = Match.GetMatch();
	const FKaijuChoice& Choice = Session.GetChoice();
	FString Who[2], Falls[2];
	for (int32 I = 0; I < 2; ++I)
	{
		const EMonsterKind Kind = (EMonsterKind)I;
		Who[I] = Session.AreBots() ? LevelName(Session.BotLevel(Kind))
			: Kind == Choice.Monster ? TEXT("Player") : Choice.Opponent == EKaijuOpponent::SecondPlayer ? TEXT("Second player") : LevelName(Choice.Level);
		for (const double Fall : Now.Fighters[I].Falls)
		{
			Falls[I] += (Falls[I].IsEmpty() ? TEXT("") : TEXT(" ")) + FString::SanitizeFloat(FMath::RoundToDouble(Fall));
		}
	}
	const FMatchTally& Golem = Match.GetTally(EMonsterKind::Golem);
	const FMatchTally& Fenrir = Match.GetTally(EMonsterKind::Fenrir);
	const bool bOver = Now.Phase == EMatchPhase::Over || Now.Phase == EMatchPhase::Result;
	const FString Winner = !bOver ? TEXT("Unfinished") : Now.Winner == INDEX_NONE ? TEXT("Draw") : KindName((EMonsterKind)Now.Winner);
	double Stuck[2] = { 0.0, 0.0 };
	for (int32 I = 0; I < 2; ++I)
	{
		const AMonsterCharacter* Monster = Match.GetMonster((EMonsterKind)I);
		const AKaijuBotController* Bot = Monster ? Cast<AKaijuBotController>(Monster->GetController()) : nullptr;
		Stuck[I] = Bot ? Bot->GetLongestStuck() : 0.0;
	}
	const FString Line = FString::Printf(TEXT("%s,%.1f,%s,%d,%s,%s,%s,%s,%.0f,%.0f,%d,%d,%.0f,%.0f,%.1f,%.1f"), *FDateTime::Now().ToString(TEXT("%Y-%m-%d %H:%M:%S")), Now.Clock, *Winner,
		Now.bDoubleKnockout ? 1 : 0, *Who[0], *Who[1], *Falls[0], *Falls[1], Golem.DamageDealt, Fenrir.DamageDealt, Golem.Buildings, Fenrir.Buildings, Golem.LongestThrow, Fenrir.LongestThrow,
		Stuck[0], Stuck[1]);
	UE_LOG(LogKaiju, Display, TEXT("Match: %s"), *Line);

	const FString File = FPaths::ProjectLogDir() / TEXT("Matches.csv");
	FString Text = Line + LINE_TERMINATOR;
	if (!IFileManager::Get().FileExists(*File))
	{
		Text = FString(TEXT("When,Seconds,Winner,DoubleKnockout,Golem,Fenrir,GolemFalls,FenrirFalls,GolemDamage,FenrirDamage,GolemBuildings,FenrirBuildings,GolemThrow,FenrirThrow,GolemStuck,FenrirStuck")) + LINE_TERMINATOR + Text;
	}
	FFileHelper::SaveStringToFile(Text, *File, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM, &IFileManager::Get(), FILEWRITE_Append);
}

AActor* AKaijuGameMode::ChoosePlayerStart_Implementation(AController* Player)
{
	AActor* Where = MonstersSpawned < MonsterCount ? FindStart((EMonsterKind)MonstersSpawned) : nullptr;
	return Where ? Where : Super::ChoosePlayerStart_Implementation(Player);
}

void AKaijuGameMode::FinishRestartPlayer(AController* NewPlayer, const FRotator& StartRotation)
{
	// The engine looks level along the player start, after the monster was already taken over.
	Super::FinishRestartPlayer(NewPlayer, StartRotation);
	if (AKaijuPlayerController* Player = Cast<AKaijuPlayerController>(NewPlayer))
	{
		Player->LookAhead();
	}
}

APawn* AKaijuGameMode::SpawnDefaultPawnAtTransform_Implementation(AController* NewPlayer, const FTransform& SpawnTransform)
{
	return MonstersSpawned < MonsterCount ? SpawnMonster((EMonsterKind)MonstersSpawned, SpawnTransform) : nullptr;
}

AMonsterCharacter* AKaijuGameMode::SpawnMonster(EMonsterKind Kind, const FTransform& Where)
{
	AMonsterCharacter* Monster = AMonsterCharacter::SpawnStanding(*GetWorld(), *LoadData(Kind), Where.GetLocation(), Where.Rotator().Yaw);
	MonstersSpawned += Monster ? 1 : 0;
	GetWorld()->GetSubsystem<UKaijuMatchSubsystem>()->SetMonster(Kind, Monster);
	return Monster;
}

AActor* AKaijuGameMode::FindStart(EMonsterKind Kind) const
{
	const FName Tag(*KindName(Kind));
	for (TActorIterator<APlayerStart> It(GetWorld()); It; ++It)
	{
		if (It->PlayerStartTag == Tag)
		{
			return *It;
		}
	}
	return nullptr;
}

UMonsterData* AKaijuGameMode::LoadData(EMonsterKind Kind) const
{
	const FString Name = TEXT("DA_") + KindName(Kind);
	if (UMonsterData* Data = LoadObject<UMonsterData>(nullptr, *FString::Printf(TEXT("/Game/Monsters/%s.%s"), *Name, *Name)))
	{
		return Data;
	}
	UE_LOG(LogKaiju, Error, TEXT("%s is missing, using the starting numbers. Run Scripts/make_content.py."), *Name);
	return UMonsterData::MakeStarting(Kind);
}
