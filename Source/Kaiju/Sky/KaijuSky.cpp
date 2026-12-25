#include "Sky/KaijuSky.h"
#include "City/CityData.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/AudioComponent.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/VolumetricCloudComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/GameInstance.h"
#include "Engine/LocalPlayer.h"
#include "Engine/SkyLight.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/GameplayStatics.h"
#include "KaijuUnits.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Materials/MaterialInstanceDynamic.h"

namespace
{
	/** Share of the way to the wanted storm in one second */
	constexpr double Change = 0.25;
	/** Rain begins here, lightning a little later. */
	constexpr double RainFrom = 0.45;
	constexpr double FlashFrom = 0.55;
	constexpr double FlashTime = 0.45;
	constexpr double FlashLight = 7.0;
	/** The light on the side of a monster that faces the camera, before and in the storm */
	constexpr double FillCalm = 0.22;
	constexpr double FillStorm = 0.7;
	/**
	 * So many times as strong in the scenes before and after a fight. In a storm that is more than the sun has left, so the
	 * engine takes this light for the haze, too, and since it doesn't light any, the scene stays clear.
	 */
	constexpr double SceneCalm = 1.5;
	constexpr double SceneStorm = 2.8;
	/** Share of the way to the wanted loudness in one second */
	constexpr double MusicChange = 0.8;

	/** Three sheets of rain round each camera, near and far, so it has depth. Metres. */
	constexpr double Sheets[] = { 9.0, 24.0, 60.0 };

	/** The players in front of this screen: one, or two side by side */
	TArray<APlayerController*> PlayersAt(const UWorld& World)
	{
		TArray<APlayerController*> Found;
		for (const ULocalPlayer* Player : World.GetGameInstance() ? World.GetGameInstance()->GetLocalPlayers() : TArray<ULocalPlayer*>())
		{
			if (Player->PlayerController && Player->PlayerController->GetWorld() == &World)
			{
				Found.Add(Player->PlayerController);
			}
		}
		return Found;
	}

	double After(double Value, double From) { return FMath::Clamp((Value - From) / (1.0 - From), 0.0, 1.0); }
}

bool UKaijuSky::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuSky::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuSky, STATGROUP_Tickables);
}

void UKaijuSky::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	// Only a level that was given a harbour sky has weather.
	for (TActorIterator<ADirectionalLight> It(&World); It; ++It)
	{
		Sun = Cast<UDirectionalLightComponent>(It->GetLightComponent());
		SunAtFirst = Sun->Intensity;
	}
	for (TActorIterator<ASkyLight> It(&World); It; ++It)
	{
		Dome = It->GetLightComponent();
		DomeAtFirst = Dome->Intensity;
	}
	for (TActorIterator<AExponentialHeightFog> It(&World); It; ++It)
	{
		Haze = It->GetComponent();
		HazeAtFirst = Haze->FogDensity;
	}
	if (!Sun || !Dome || !Haze || IsRunningDedicatedServer())
	{
		return;
	}
	if (ADirectionalLight* Bolt = World.SpawnActor<ADirectionalLight>(FVector::ZeroVector, FRotator(-52.0, 130.0, 0.0)))
	{
		Lightning = Cast<UDirectionalLightComponent>(Bolt->GetLightComponent());
		Lightning->SetMobility(EComponentMobility::Movable);
		Lightning->SetAtmosphereSunLight(false);
		Lightning->SetLightColor(FLinearColor(0.72f, 0.82f, 1.f));
		Lightning->SetIntensity(0.f);
		Lightning->SetVisibility(false);
	}
	for (TActorIterator<AVolumetricCloud> It(&World); It; ++It)
	{
		if (UVolumetricCloudComponent* Cover = It->FindComponentByClass<UVolumetricCloudComponent>())
		{
			Clouds = UMaterialInstanceDynamic::Create(Cover->GetMaterial(), this);
			Cover->SetMaterial(Clouds);
		}
	}
	CityLoop = StartLoop(TEXT("/Game/City/Sounds/S_City_Loop.S_City_Loop"));
	StormLoop = StartLoop(TEXT("/Game/City/Sounds/S_Storm_Loop.S_Storm_Loop"));
	MusicLoop = StartLoop(TEXT("/Game/City/Sounds/S_Music_Loop.S_Music_Loop"));
}

UAudioComponent* UKaijuSky::StartLoop(const TCHAR* Path)
{
	USoundBase* Sound = LoadObject<USoundBase>(nullptr, Path, nullptr, LOAD_NoWarn | LOAD_Quiet);
	UAudioComponent* Loop = Sound ? UGameplayStatics::SpawnSound2D(this, Sound, 0.001f, 1.f, 0.f, nullptr, false, false) : nullptr;
	return Loop;
}

void UKaijuSky::FollowMatch(double Dt)
{
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	const EMatchPhase Phase = Match ? Match->GetMatch().Phase : EMatchPhase::Waiting;
	if (Phase != EMatchPhase::Waiting)
	{
		Wanted = Match->GetStorm();
	}
	// It grows with the storm, and leaves the last blow alone.
	const double Loud = Phase == EMatchPhase::Fight ? 0.6 + 0.4 * Storm : Phase == EMatchPhase::Over ? 0.15 : 0.5;
	Music += (Loud - Music) * (1.0 - FMath::Exp(-MusicChange * Dt));

	if (Thunder > 0.0 && (Thunder -= Dt) <= 0.0 && Match)
	{
		Match->Play(Match->GetData().Thunder, Random.FRandRange(0.35f, 0.75f));
	}
}

void UKaijuSky::Rain(double Strength)
{
	UStaticMesh* Mesh = Strength > 0.0 ? LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder")) : nullptr;
	UMaterialInterface* Material = Strength > 0.0 ? LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/City/Materials/M_Rain.M_Rain"), nullptr, LOAD_NoWarn | LOAD_Quiet) : nullptr;
	const TArray<APlayerController*> Players = Mesh && Material ? PlayersAt(*GetWorld()) : TArray<APlayerController*>();
	for (int32 I = 0; I < Players.Num() * UE_ARRAY_COUNT(Sheets); ++I)
	{
		if (!Curtains.IsValidIndex(I))
		{
			const double Radius = Sheets[I % UE_ARRAY_COUNT(Sheets)];
			AActor* Actor = GetWorld()->SpawnActor<AActor>();
			UStaticMeshComponent* Curtain = NewObject<UStaticMeshComponent>(Actor);
			Actor->SetRootComponent(Curtain);
			Curtain->SetMobility(EComponentMobility::Movable);
			Curtain->SetStaticMesh(Mesh);
			Curtain->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Curtain->SetCastShadow(false);
			Curtain->bReceivesDecals = false;
			Curtain->SetWorldScale3D(FVector(Radius * 2.0, Radius * 2.0, Radius * 3.0));
			Curtain->RegisterComponent();
			UMaterialInstanceDynamic* Paint = Curtain->CreateDynamicMaterialInstance(0, Material);
			Paint->SetScalarParameterValue(TEXT("Radius"), Radius);
			Curtains.Add(Curtain);
			RainPaint.Add(Paint);
		}
		APlayerController* Mine = Players[I / UE_ARRAY_COUNT(Sheets)];
		FVector Eye;
		FRotator Way;
		Mine->GetPlayerViewPoint(Eye, Way);
		Curtains[I]->SetWorldLocation(Eye);
		RainPaint[I]->SetScalarParameterValue(TEXT("Strength"), Strength);
		for (APlayerController* Player : Players)
		{
			// Or the other player would see it stand in the street.
			if (Player != Mine)
			{
				Player->HiddenPrimitiveComponents.AddUnique(Curtains[I].Get());
			}
		}
	}
	for (int32 I = 0; I < Curtains.Num(); ++I)
	{
		Curtains[I]->SetVisibility(I < Players.Num() * (int32)UE_ARRAY_COUNT(Sheets));
	}
}

UDirectionalLightComponent* UKaijuSky::MakeFill() const
{
	ADirectionalLight* Lamp = GetWorld()->SpawnActor<ADirectionalLight>();
	UDirectionalLightComponent* Fill = Lamp ? Cast<UDirectionalLightComponent>(Lamp->GetLightComponent()) : nullptr;
	if (Fill)
	{
		// It shines on monsters only, and on nothing around them.
		Fill->SetMobility(EComponentMobility::Movable);
		Fill->SetAtmosphereSunLight(false);
		Fill->SetCastShadows(false);
		Fill->SetLightingChannels(false, true, false);
		Fill->SetAffectGlobalIllumination(false);
		Fill->SetVolumetricScatteringIntensity(0.f);
		Fill->SetLightColor(FLinearColor(0.86f, 0.92f, 1.f));
	}
	return Fill;
}

void UKaijuSky::LightMonsters()
{
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	const bool bScene = Match && !Match->IsOwnView();
	TArray<double, TInlineAllocator<2>> Ways;
	for (FConstPlayerControllerIterator It = GetWorld()->GetPlayerControllerIterator(); It; ++It)
	{
		// In a scene everyone looks through the same camera.
		if (It->Get()->IsLocalController() && !(bScene && !Ways.IsEmpty()))
		{
			FVector Eye;
			FRotator Way;
			It->Get()->GetPlayerViewPoint(Eye, Way);
			Ways.Add(Way.Yaw);
		}
	}
	// Two players mostly look at each other. When they look the same way, their lights would add up.
	const double Shared = Ways.Num() > 1 ? FMath::Max(0.0, FMath::Cos(FMath::DegreesToRadians(Ways[1] - Ways[0]))) : 0.0;
	const double Light = FMath::Lerp(FillCalm, FillStorm, Storm) * (bScene ? FMath::Lerp(SceneCalm, SceneStorm, Storm) : 1.0) / (1.0 + Shared);
	while (Fills.Num() < Ways.Num())
	{
		Fills.Add(MakeFill());
	}
	for (int32 I = 0; I < Fills.Num(); ++I)
	{
		if (Fills[I])
		{
			Fills[I]->SetVisibility(I < Ways.Num());
			if (I < Ways.Num())
			{
				// From above and a little from the side, which shows the shape.
				Fills[I]->SetWorldRotation(FRotator(-38.0, Ways[I] + 32.0, 0.0));
				Fills[I]->SetIntensity(Light);
			}
		}
	}
}

void UKaijuSky::Flash(double Dt)
{
	if (!Lightning)
	{
		return;
	}
	const double Wild = After(Storm, FlashFrom);
	NextFlash -= Dt * Wild;
	if (NextFlash <= 0.0)
	{
		NextFlash = Random.FRandRange(5.f, 14.f);
		FlashAge = 0.0;
		Thunder = Random.FRandRange(0.5f, 2.2f);
		Lightning->SetWorldRotation(FRotator(Random.FRandRange(-65.f, -35.f), Random.FRandRange(0.f, 360.f), 0.0));
	}
	FlashAge += Dt;
	const bool bLit = FlashAge < FlashTime;
	if (bLit != Lightning->IsVisible())
	{
		Lightning->SetVisibility(bLit);
	}
	if (bLit)
	{
		// Two strokes, the second one longer.
		const double Stroke = FMath::Max(FMath::Exp(-FlashAge * 28.0), FlashAge > 0.12 ? FMath::Exp(-(FlashAge - 0.12) * 11.0) * 0.8 : 0.0);
		Lightning->SetIntensity(FlashLight * Stroke);
	}
}

void UKaijuSky::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (!Sun || !Dome || !Haze)
	{
		return;
	}
	FollowMatch(DeltaTime);
	Storm += (Wanted - Storm) * (1.0 - FMath::Exp(-Change * DeltaTime));

	// The sun goes behind the clouds first; the sky stays bright enough to fight by.
	const double Light = SunAtFirst * FMath::Lerp(1.0, 0.22, FMath::SmoothStep(0.0, 0.85, Storm));
	if (FMath::Abs(Sun->Intensity - Light) > SunAtFirst * 0.004)
	{
		Sun->SetIntensity(Light);
		Sun->SetTemperature(FMath::Lerp(4300.0, 6200.0, Storm));
		// What it sees gets much darker with the clouds, so it has to do more with it.
		Dome->SetIntensity(DomeAtFirst * FMath::Lerp(1.0, 4.2, Storm));
		Haze->SetFogDensity(HazeAtFirst * FMath::Lerp(1.0, 2.4, Storm));
		if (Clouds)
		{
			Clouds->SetScalarParameterValue(TEXT("Cloud_GlobalCoverage"), FMath::Lerp(-0.02, 0.3, Storm));
			Clouds->SetScalarParameterValue(TEXT("StormClouds"), FMath::Lerp(0.1, 0.55, Storm));
		}
	}
	Rain(After(Storm, RainFrom));
	LightMonsters();
	Flash(DeltaTime);

	const auto Volume = [](UAudioComponent* Loop, double Loud)
	{
		if (Loop)
		{
			Loop->SetVolumeMultiplier(FMath::Max(0.001, Loud));
			if (!Loop->IsPlaying() && Loud > 0.01)
			{
				Loop->Play();
			}
		}
	};
	Volume(CityLoop, FMath::Lerp(2.2, 0.8, Storm));
	Volume(StormLoop, 0.15 + 2.3 * Storm);
	Volume(MusicLoop, Music * 0.8);
}
