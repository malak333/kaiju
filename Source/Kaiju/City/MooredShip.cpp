#include "City/MooredShip.h"
#include "City/CityData.h"
#include "City/KaijuCitySubsystem.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/BoxComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Effects/KaijuEffects.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Rules/HitRules.h"

namespace
{
	/** The share of its swing that is left after every period */
	constexpr double Keeps = 0.3;
	/** Metres. What comes down this near makes waves. */
	constexpr double Shaken = 25.0;
	/** m/s behind a building that comes down, and behind a shock wave right next to it */
	constexpr double FallPush = 45.0;
	constexpr double WavePush = 25.0;
	/** Seconds */
	constexpr double GroanEvery = 4.0;
}

void FSwing::Push(double Far, double Period)
{
	Speed += Far * UE_DOUBLE_TWO_PI / Period;
}

void FSwing::Advance(double Period, double Dt)
{
	const double Turn = UE_DOUBLE_TWO_PI / Period;
	const double Drag = -2.0 * FMath::Loge(Keeps) / Period;
	for (double Left = Dt; Left > 0.0; Left -= 1.0 / 60.0)
	{
		const double Step = FMath::Min(Left, 1.0 / 60.0);
		Speed -= (Turn * Turn * Off + Drag * Speed) * Step;
		Off += Speed * Step;
	}
}

AMooredShip::AMooredShip()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.bStartWithTickEnabled = false;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent->SetMobility(EComponentMobility::Static);
	Body = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Body"));
	Body->SetupAttachment(RootComponent);
	Body->SetMobility(EComponentMobility::Movable);
	Body->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Body->bReceivesDecals = false;
}

void AMooredShip::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);
	Body->SetStaticMesh(Mesh);
}

void AMooredShip::BeginPlay()
{
	Super::BeginPlay();
	for (const FBox& Wall : Walls)
	{
		UBoxComponent* Box = NewObject<UBoxComponent>(this);
		Box->SetupAttachment(RootComponent);
		Box->SetMobility(EComponentMobility::Static);
		Box->SetRelativeLocation(Wall.GetCenter() * Kaiju::Metre);
		Box->SetBoxExtent(Wall.GetExtent() * Kaiju::Metre);
		Box->SetCollisionProfileName(TEXT("Building"));
		Box->SetGenerateOverlapEvents(false);
		Box->RegisterComponent();
	}
	if (UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>())
	{
		City->OnNews.AddUObject(this, &AMooredShip::React);
	}
	if (UKaijuCombatSubsystem* Combat = GetWorld()->GetSubsystem<UKaijuCombatSubsystem>())
	{
		Combat->OnWave.AddWeakLambda(this, [this](const FVector& Origin, double Radius)
		{
			const FVector2D From = FVector2D(Origin) / Kaiju::Metre;
			const FVector2D Way = Nearest(From) - From;
			if (Way.Size() < Radius)
			{
				Rock(From, KaijuRules::WayOf(Way), WavePush * (1.0 - Way.Size() / Radius));
			}
		});
	}
}

FVector2D AMooredShip::Nearest(const FVector2D& To) const
{
	FVector2D Best = FVector2D(GetActorLocation()) / Kaiju::Metre;
	double Least = UE_BIG_NUMBER;
	for (const FBox& Wall : Walls)
	{
		FFootprint One;
		One.Center = FVector2D(GetActorTransform().TransformPosition(Wall.GetCenter() * Kaiju::Metre)) / Kaiju::Metre;
		One.Half = FVector2D(Wall.GetExtent());
		One.Yaw = GetActorRotation().Yaw;
		if (One.Distance(To) < Least)
		{
			Least = One.Distance(To);
			Best = One.Nearest(To);
		}
	}
	return Best;
}

void AMooredShip::Strike(const FVector& Place, const FVector2D& Way, double Push)
{
	Rock(FVector2D(Place), Way, Push);
	UKaijuEffects* Effects = GetWorld()->GetSubsystem<UKaijuEffects>();
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (!Effects || !City)
	{
		return;
	}
	const double Hard = FMath::Clamp(Push / 35.0, 0.3, 1.0);
	const FVector Hull(Nearest(FVector2D(Place)), Place.Z);
	Effects->Burst(City->GetData().Struck, Hull, 0.4 * Hard, FVector(Way, 0.0) * -6.0);
	Effects->Play(City->GetData().HeavyWallSounds.Sounds, Hull, 0.8 + 0.7 * Hard);
	Effects->OnShake.Broadcast(Hull * Kaiju::Metre, 0.35 * Hard, 200.0);
	if (GetWorld()->GetTimeSeconds() > LastGroan + GroanEvery)
	{
		LastGroan = GetWorld()->GetTimeSeconds();
		Effects->Play(City->GetData().GroanSounds.Sounds, Hull, 0.7 + 0.6 * Hard);
	}
}

void AMooredShip::Rock(const FVector2D& From, const FVector2D& Way, double Push)
{
	const FVector2D Abeam(GetActorRightVector());
	const double Side = (Way | Abeam) * Push;
	Roll.Push(FMath::Clamp(Side * Heel, -MostHeel, MostHeel), Period);
	Roll.Speed = FMath::Clamp(Roll.Speed, -MostHeel * UE_DOUBLE_TWO_PI / Period, MostHeel * UE_DOUBLE_TWO_PI / Period);
	Drift.Push(FMath::Clamp(Side * Give, -3.0, 3.0), Period);
	SetActorTickEnabled(true);

	UKaijuEffects* Effects = GetWorld()->GetSubsystem<UKaijuEffects>();
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (!Effects || !City)
	{
		return;
	}
	// The side that goes down throws the water up, all along the hull.
	const FVector2D Along(GetActorForwardVector());
	const double Hard = FMath::Clamp(FMath::Abs(Side) / 30.0, 0.0, 1.0);
	const double Level = City->GetData().WaterLevel;
	for (int32 I = -2; I <= 2 && Hard > 0.1; ++I)
	{
		const FVector2D Beside = Nearest(From) + Along * I * 14.0;
		const FVector2D Out = Abeam * FMath::Sign(Side);
		const FVector2D Edge = Nearest(Beside + Out * 60.0);
		Effects->Burst(City->GetData().Splash, FVector(Edge, Level), Hard * (1.0 - FMath::Abs(I) * 0.2), FVector(Out * 5.0, 3.0));
	}
}

void AMooredShip::React(const FCityEvent& Event)
{
	if (Event.What != ECityNews::Lands && Event.What != ECityNews::Breaks)
	{
		return;
	}
	if (FVector2D::Distance(Nearest(FVector2D(Event.Place)), FVector2D(Event.Place)) < Shaken)
	{
		Strike(Event.Place, Event.Direction, FallPush);
	}
}

void AMooredShip::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	Roll.Advance(Period, DeltaTime);
	Drift.Advance(Period, DeltaTime);
	if (Roll.IsCalm() && Drift.IsCalm())
	{
		Roll = Drift = FSwing();
		SetActorTickEnabled(false);
	}
	Body->SetRelativeLocationAndRotation(FVector(0.0, Drift.Off, 0.0) * Kaiju::Metre, FRotator(0.0, 0.0, Roll.Off));
}

void AMooredShip::SetFade(int32 Viewer, double Fade)
{
	Seen.Fades[Viewer] = Fade;
	if (Mesh)
	{
		Seen.Show(*Body, [this](int32 Slot) { return Mesh->GetMaterial(Slot); });
	}
}
