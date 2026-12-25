#include "Match/KaijuSession.h"
#include "Engine/GameInstance.h"
#include "Engine/LocalPlayer.h"
#include "Engine/World.h"
#include "Kaiju.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "UObject/UObjectIterator.h"

namespace
{
	const TCHAR* SaveName = TEXT("Kaiju");

	template <typename T>
	bool Read(const FString& Word, T& Out)
	{
		const int64 Value = StaticEnum<T>()->GetValueByNameString(Word);
		if (Value == INDEX_NONE)
		{
			return false;
		}
		Out = (T)Value;
		return true;
	}

	bool ReadLevel(const FString& Word, int32& Out)
	{
		if (!Word.IsNumeric())
		{
			return false;
		}
		Out = FMath::Clamp(FCString::Atoi(*Word), KaijuBot::Easiest, KaijuBot::Hardest);
		return true;
	}

	TArray<FString> Switch(const TCHAR* Name)
	{
		FString Value;
		TArray<FString> Words;
		FParse::Value(FCommandLine::Get(), Name, Value, false);
		Value.ParseIntoArray(Words, TEXT(","));
		return Words;
	}
}

void UKaijuSession::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	Save = Cast<UKaijuSave>(UGameplayStatics::LoadGameFromSlot(SaveName, 0));
	if (!Save)
	{
		Save = NewObject<UKaijuSave>(this);
	}
}

void UKaijuSession::Store()
{
	if (bKeepSave)
	{
		UGameplayStatics::SaveGameToSlot(Save, SaveName, 0);
	}
}

EKaijuStart UKaijuSession::DecideStart(const FString& Options)
{
	const bool bFirst = !bStarted;
	bStarted = true;
	if (Asked)
	{
		const EKaijuStart Start = *Asked;
		Asked.Reset();
		return Start;
	}
	if (UGameplayStatics::HasOption(Options, TEXT("Fight"))) { return EKaijuStart::Fight; }
	if (UGameplayStatics::HasOption(Options, TEXT("Title"))) { return EKaijuStart::Title; }
	if (UGameplayStatics::HasOption(Options, TEXT("Free"))) { return EKaijuStart::FreePlay; }

	if (bFirst)
	{
		if (const TArray<FString> Levels = Switch(TEXT("KaijuBots=")); !Levels.IsEmpty())
		{
			bBots = true;
			bKeepSave = false;
			ReadLevel(Levels[0], Bots[0]);
			ReadLevel(Levels.Last(), Bots[1]);
			FParse::Value(FCommandLine::Get(), TEXT("KaijuFights="), FightsLeft);
			FParse::Value(FCommandLine::Get(), TEXT("KaijuSeed="), Seed);
			return EKaijuStart::Fight;
		}
		if (const TArray<FString> Words = Switch(TEXT("KaijuFight=")); !Words.IsEmpty())
		{
			bKeepSave = false;
			for (const FString& Word : Words)
			{
				if (!Read(Word, Save->Choice.Monster) && !ReadLevel(Word, Save->Choice.Difficulty) && !Read(Word, Save->Choice.Opponent) && Word == TEXT("Player"))
				{
					Save->Choice.Opponent = EKaijuOpponent::SecondPlayer;
				}
			}
			return EKaijuStart::Fight;
		}
		if (FParse::Param(FCommandLine::Get(), TEXT("KaijuTitle")))
		{
			bKeepSave = false;
			return EKaijuStart::Title;
		}
	}

	FString Commands;
	if (FParse::Value(FCommandLine::Get(), TEXT("ExecCmds="), Commands, false) && Commands.Contains(TEXT("Kaiju")))
	{
		return EKaijuStart::FreePlay;
	}
	return EKaijuStart::Title;
}

void UKaijuSession::FightAgain()
{
	Asked = EKaijuStart::Fight;
	Reload();
}

void UKaijuSession::ChooseAgain()
{
	Asked = EKaijuStart::Choose;
	// The other half of the screen goes away with the second player.
	if (ULocalPlayer* Second = GetGameInstance()->GetLocalPlayerByIndex(1))
	{
		GetGameInstance()->RemoveLocalPlayer(Second);
	}
	Reload();
}

bool UKaijuSession::CountFight()
{
	++Seed;
	return --FightsLeft <= 0;
}

void UKaijuSession::KeepLoaded()
{
	Kept.Reset();
	for (TObjectIterator<UObject> It; It; ++It)
	{
		// Not the level itself: it has to go, or the city would stay broken.
		if (It->IsAsset() && !It->GetPackage()->ContainsMap() && It->GetPackage()->GetName().StartsWith(TEXT("/Game/")))
		{
			Kept.Add(*It);
		}
	}
}

void UKaijuSession::Reload()
{
	if (UWorld* World = GetGameInstance()->GetWorld())
	{
		KeepLoaded();
		// The name without a prefix, because a level played in the editor carries one.
		UGameplayStatics::OpenLevel(World, *UGameplayStatics::GetCurrentLevelName(World));
	}
}
