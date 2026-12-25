#include "City/KaijuCityEffects.h"
#include "City/BuildingData.h"
#include "City/CityData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/AudioComponent.h"
#include "Components/DecalComponent.h"
#include "Effects/KaijuEffects.h"
#include "Engine/OverlapResult.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineModule.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "GeometryCollection/GeometryCollectionComponent.h"
#include "GeometryCollection/GeometryCollectionObject.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "PBDRigidsSolver.h"
#include "Rendering/NaniteResources.h"
#include "RenderingThread.h"
#include "RendererInterface.h"
#include "StaticMeshResources.h"
#include "Physics/Experimental/PhysScene_Chaos.h"
#include "PhysicsEngine/PhysicsObjectExternalInterface.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/LyingRules.h"

namespace
{
	/** Seconds a fallen building goes on giving off dust, and between one cloud and the next */
	constexpr double CloudTime = 1.7;
	constexpr double CloudEvery = 0.4;
	/** Pieces of buildings fall as fast as everything else here, faster than in real life. The solver knows them as a group with a gravity of its own. */
	constexpr double DebrisGravity = 24.5;
	constexpr int32 DebrisGroup = 1;
	/** They lie there this long, then sink into the street, and slower than they fell. Seconds and m/s2. */
	constexpr double DebrisLife = 6.0;
	constexpr double SinkTime = 3.2;
	constexpr double SinkGravity = 4.2;
	/** Share of the dust of the fall that comes up while they sink */
	constexpr double SinkDust = 0.4;
	constexpr int32 SinkGroup = 2;
	constexpr int32 MostDebris = 5;
	/** m/s the pieces start with at most */
	constexpr double FastestDebris = 38.0;
	/** Metres around the bones of a lying body in which a car is flat, and in which it is pushed aside. Seconds between two looks. */
	constexpr double LiesOn = 4.0;
	constexpr double LiesBeside = 8.0;
	constexpr double LieEvery = 0.08;
	/** A run this fast blows out windows this near. */
	constexpr double GlassSpeed = 45.0;
	constexpr double GlassReach = 20.0;
	/** Metres from a monster within which buildings can be hit before their next state is loaded, and how often that is looked at */
	constexpr double LoadWithin = 45.0;
	constexpr double LoadEvery = 0.25;
	/** The most the engine keeps a request for */
	constexpr uint32 LoadFrames = 30;

	double SizeOf(EBuildingClass Class) { return Class == EBuildingClass::Weak ? 0.45 : Class == EBuildingClass::Medium ? 0.75 : 1.0; }
}

bool UKaijuCityEffects::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuCityEffects::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuCityEffects, STATGROUP_Tickables);
}

void UKaijuCityEffects::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Effects = World.GetSubsystem<UKaijuEffects>();
	if (UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>())
	{
		Data = &City->GetData();
		City->OnNews.AddUObject(this, &UKaijuCityEffects::React);
	}
	if (Effects)
	{
		Effects->OnStep.AddUObject(this, &UKaijuCityEffects::StepOnCars);
		Effects->OnDown.AddWeakLambda(this, [this](const AMonsterCharacter& Monster, const FVector&, double) { LieOnCars(Monster, true); });
	}
	if (FPhysScene* Scene = World.GetPhysicsScene())
	{
		Scene->GetSolver()->EnqueueCommandImmediate([Solver = Scene->GetSolver()]()
		{
			Solver->GetEvolution()->GetGravityForces().SetAcceleration(Chaos::FVec3(0.0, 0.0, -DebrisGravity * Kaiju::Metre), DebrisGroup);
			Solver->GetEvolution()->GetGravityForces().SetAcceleration(Chaos::FVec3(0.0, 0.0, -SinkGravity * Kaiju::Metre), SinkGroup);
		});
	}
	Prepare(World);
}

void UKaijuCityEffects::React(const FCityEvent& Event)
{
	if (!Effects || !Data)
	{
		return;
	}
	const FVector Way(Event.Direction, 0.0);
	const ADestructibleBuilding* Building = Event.Building.Get();
	if (!Building)
	{
		if (Event.What == ECityNews::RubbleUsed)
		{
			Effects->Burst(Data->Crumble, Event.Place, 1.0);
			Effects->Play(Data->RebuildSounds.Sounds, Event.Place, 1.4);
		}
		return;
	}
	const double Size = SizeOf(Building->GetClassOf());

	switch (Event.What)
	{
	case ECityNews::Struck:
	{
		const double Hard = FMath::Clamp(Event.Strength / 130.0, 0.25, 1.0);
		Effects->Burst(Data->Struck, Event.Place, Hard, Way * 8.0);
		Effects->Play(Hard > 0.55 ? Data->HeavyWallSounds.Sounds : Data->LightWallSounds.Sounds, Event.Place, 0.7 + Hard * 0.7);
		Effects->OnShake.Broadcast(Event.Place * Kaiju::Metre, 0.35 * Hard, 200.0);
		break;
	}
	case ECityNews::Damaged:
		Effects->Play(Data->GlassSounds.Sounds, Event.Place, 1.1);
		break;
	case ECityNews::Groans:
		Effects->Play(Data->GroanSounds.Sounds, Event.Place + FVector(0, 0, 15.0), 1.0 + Size * 0.7);
		Effects->OnShake.Broadcast(Event.Place * Kaiju::Metre, 0.25, 250.0);
		Effects->Burst(Data->Crumble, Event.Place + FVector(0, 0, Building->GetCut()), 0.5 + Size * 0.4);
		Mark(*Building);
		break;
	case ECityNews::Topples:
		Mark(*Building);
		for (FMark& One : Marks)
		{
			if (One.Building == Building && !One.Sound.IsValid())
			{
				One.Sound = Effects->Start(Data->FallSounds.Sounds, Event.Place + FVector(0, 0, Building->GetHeight() * 0.4), 0.9 + Size * 0.6);
			}
		}
		break;
	case ECityNews::KnocksOver:
	case ECityNews::Held:
		Effects->Burst(Data->Struck, Event.Place, 1.0, Way * 10.0);
		Effects->Play(Data->HeavyWallSounds.Sounds, Event.Place, 1.6);
		Effects->OnShake.Broadcast(Event.Place * Kaiju::Metre, 0.6 * Size, 400.0);
		if (Event.What == ECityNews::Held)
		{
			Unmark(*Building);
		}
		break;
	case ECityNews::Breaks:
	case ECityNews::Lands:
	{
		Unmark(*Building);
		BuryCars(*Building);
		// The dust runs out along everything that came down.
		const FVector Hinge(Building->GetPiece().Hinge, Building->GetGround());
		Clouds.Add({ Hinge, Way, FVector::Dist2D(Hinge, Event.Place) * 2.0, Building->GetPiece().HalfWidth, 0.55 + Size * 0.45 });
		Scatter(*Building, Clouds.Last());
		const EBuildingClass Class = Building->GetClassOf();
		Effects->Play((Class == EBuildingClass::Weak ? Data->SmallCollapseSounds : Class == EBuildingClass::Medium ? Data->MediumCollapseSounds : Data->LargeCollapseSounds).Sounds,
			Event.Place, 1.2 + Size * 0.8);
		Effects->OnShake.Broadcast(Event.Place * Kaiju::Metre, 0.55 + Size * 0.45, 500.0);
		break;
	}
	case ECityNews::Flattened:
		Effects->Burst(Data->Collapse, Event.Place, 0.6);
		Effects->Play(Data->SmallCollapseSounds.Sounds, Event.Place, 1.3);
		break;
	default:
		break;
	}
}

void UKaijuCityEffects::Mark(const ADestructibleBuilding& Building)
{
	if (Marks.ContainsByPredicate([&](const FMark& One) { return One.Building == &Building; }))
	{
		return;
	}
	FMark& One = Marks.AddDefaulted_GetRef();
	One.Building = &Building;
	if (Data->ShadowMaterial)
	{
		const FFallingPiece& Piece = Building.GetPiece();
		const double Reach = Piece.Reach();
		const FVector Middle(Piece.Hinge + Piece.Direction * Reach * 0.5, Building.GetGround());
		const double Yaw = FMath::RadiansToDegrees(FMath::Atan2(Piece.Direction.Y, Piece.Direction.X));
		AActor* Actor = GetWorld()->SpawnActor<AActor>();
		UDecalComponent* Decal = NewObject<UDecalComponent>(Actor);
		Actor->SetRootComponent(Decal);
		// Before anyone sees it, or it flashes up at full strength for a moment.
		One.Paint = UMaterialInstanceDynamic::Create(Data->ShadowMaterial, Decal);
		One.Paint->SetScalarParameterValue(TEXT("Strength"), 0.f);
		One.Paint->SetVectorParameterValue(TEXT("Size"), FLinearColor(Reach, Piece.HalfWidth * 2.0, 0.f));
		Decal->SetDecalMaterial(One.Paint.Get());
		Decal->DecalSize = FVector(9.0, Piece.HalfWidth, Reach * 0.5) * Kaiju::Metre;
		Decal->SetFadeScreenSize(0.f);
		Decal->SetWorldLocationAndRotation(Middle * Kaiju::Metre, FRotator(-90.0, Yaw, 0.0));
		Decal->RegisterComponent();
		One.Decal = Decal;
	}
}

void UKaijuCityEffects::Unmark(const ADestructibleBuilding& Building)
{
	for (int32 I = Marks.Num() - 1; I >= 0; --I)
	{
		if (Marks[I].Building == &Building)
		{
			if (Marks[I].Decal.IsValid())
			{
				Marks[I].Decal->GetOwner()->Destroy();
			}
			if (Marks[I].Sound.IsValid())
			{
				Marks[I].Sound->FadeOut(0.25f, 0.f);
			}
			Marks.RemoveAtSwap(I);
		}
	}
}

UGeometryCollectionComponent* UKaijuCityEffects::Lay(UWorld& World, const UBuildingData& Kind, const FTransform& Where, const FVector& Speed, const FVector& Spin, const FLinearColor& Tint)
{
	// Everything has to be known before it is registered: that is when it gets its bodies.
	AActor* Actor = World.SpawnActor<AActor>();
	UGeometryCollectionComponent* Pieces = NewObject<UGeometryCollectionComponent>(Actor);
	Actor->SetRootComponent(Pieces);
	Pieces->SetMobility(EComponentMobility::Movable);
	Pieces->SetWorldTransform(Where);
	Pieces->SetRestCollection(Kind.Debris);
	Pieces->SetCollisionProfileName(TEXT("Debris"));
	Pieces->SetGenerateOverlapEvents(false);
	Pieces->SetCanEverAffectNavigation(false);
	Pieces->BodyInstance.bSimulatePhysics = true;
	Pieces->GravityGroupIndex = DebrisGroup;
	Pieces->bReceivesDecals = false;
	Pieces->InitialVelocityType = EInitialVelocityTypeEnum::Chaos_Initial_Velocity_User_Defined;
	Pieces->InitialAngularVelocity = Spin;
	Pieces->InitialLinearVelocity = Speed;
	for (int32 Slot = 0; Slot < 3; ++Slot)
	{
		Pieces->SetDefaultCustomPrimitiveDataFloat(2 + Slot, Tint.Component(Slot));
	}
	Pieces->SetDefaultCustomPrimitiveDataFloat(1, 1.f);
	Pieces->RegisterComponent();
	Pieces->CrumbleActiveClusters();
	return Pieces;
}

void UKaijuCityEffects::Prepare(UWorld& World)
{
	if (IsRunningDedicatedServer())
	{
		return;
	}
	UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>();
	TSet<const UBuildingData*> Kinds;
	for (TActorIterator<ADestructibleBuilding> It(&World); It; ++It)
	{
		if (It->Data && !Kinds.Contains(It->Data))
		{
			Kinds.Add(It->Data);
		}
	}
	for (const UBuildingData* Kind : Kinds)
	{
		if (Kind->Debris)
		{
			for (UMaterialInterface* Material : Kind->Debris->Materials)
			{
				City->SeeThrough(Material);
			}
			Lay(World, *Kind, FTransform(FVector(0, 0, -150.0 * Kaiju::Metre)), FVector::ZeroVector, FVector::ZeroVector, FLinearColor::White)->GetOwner()->Destroy();
		}
	}
}

void UKaijuCityEffects::Scatter(const ADestructibleBuilding& Building, const FCloud& Dust)
{
	if (!Building.Data->Debris || IsRunningDedicatedServer())
	{
		return;
	}
	const FTransform Where = Building.GetTopTransform();
	const FFallingPiece& Piece = Building.GetPiece();
	const FVector Hinge = FVector(Piece.Hinge, Building.GetGround() + Piece.Cut) * Kaiju::Metre;
	const FVector Spin = (FVector::UpVector ^ FVector(Piece.Direction, 0.0)) * FMath::Min(Building.GetFall().Speed, 1.5);
	const FVector Middle = Where.TransformPosition(FVector(0, 0, (Building.Data->Height + Building.Data->Cut) * 0.5 * Kaiju::Metre));

	UGeometryCollectionComponent* Pieces = Lay(*GetWorld(), *Building.Data, Where, (Spin ^ (Middle - Hinge)).GetClampedToMaxSize(FastestDebris * Kaiju::Metre), Spin, Building.Tint);
	if (Debris.Num() >= MostDebris && Debris[0].Pieces.IsValid())
	{
		Debris[0].Pieces->GetOwner()->Destroy();
	}
	if (Debris.Num() >= MostDebris)
	{
		Debris.RemoveAt(0);
	}
	Debris.Add({ Pieces, Dust });
}

void UKaijuCityEffects::StepOnCars(const AMonsterCharacter& Monster, const FVector& Step, double Strength)
{
	const double Foot = Monster.GetData()->Radius * 0.55;
	TArray<FOverlapResult> Near;
	GetWorld()->OverlapMultiByObjectType(Near, Step * Kaiju::Metre, FQuat::Identity, FCollisionObjectQueryParams(ECC_PhysicsBody),
		FCollisionShape::MakeSphere(Foot * 2.2 * Kaiju::Metre));
	for (const FOverlapResult& One : Near)
	{
		UPrimitiveComponent* Car = One.GetComponent();
		if (!Car || !Car->IsSimulatingPhysics())
		{
			continue;
		}
		const FVector Out = Car->GetComponentLocation() / Kaiju::Metre - Step;
		// Containers are kicked, not flattened.
		if (Out.Size2D() < Foot && Out.Z < 5.0 && !Car->ComponentHasTag(TEXT("Flat")) && Car->ComponentHasTag(TEXT("Car")))
		{
			Flatten(*Car, Step);
		}
		else if (Out.Size2D() >= Foot * 0.6)
		{
			Kick(*Car, (Out.GetSafeNormal2D() * 7.0 + FVector(0, 0, 4.0) + Monster.GetVelocity() / Kaiju::Metre * 0.35) * Strength);
		}
	}
}

void UKaijuCityEffects::Flatten(UPrimitiveComponent& Car, const FVector& At)
{
	Car.ComponentTags.Add(TEXT("Flat"));
	Car.SetWorldScale3D(Car.GetComponentScale() * FVector(1.08, 1.12, 0.36));
	Effects->Play(Data->CarSounds.Sounds, At, 1.0);
	Effects->Burst(Data->Glass, At, 0.4);
}

void UKaijuCityEffects::Kick(UPrimitiveComponent& Car, const FVector& Way)
{
	const double Light = FMath::Clamp(FMath::Pow(1500.0 / FMath::Max(1.0, (double)Car.GetMass()), 0.3), 0.35, 1.0);
	Car.AddImpulse(Way * Light * Kaiju::Metre, NAME_None, true);
	Car.AddAngularImpulseInRadians(Random.GetUnitVector() * 1.2 * Light, NAME_None, true);
}

void UKaijuCityEffects::LieOnCars(const AMonsterCharacter& Monster, bool bLands)
{
	const TArray<FVector> Low = Monster.GetLying().Below(10.0);
	if (Low.IsEmpty())
	{
		return;
	}
	const FBox Under = FBox(Low).ExpandBy(LiesBeside);
	TArray<FOverlapResult> Near;
	GetWorld()->OverlapMultiByObjectType(Near, Under.GetCenter() * Kaiju::Metre, FQuat::Identity, FCollisionObjectQueryParams(ECC_PhysicsBody),
		FCollisionShape::MakeBox(Under.GetExtent() * Kaiju::Metre));
	for (const FOverlapResult& One : Near)
	{
		UPrimitiveComponent* Car = One.GetComponent();
		if (!Car || !Car->IsSimulatingPhysics() || Car->ComponentHasTag(TEXT("Flat")))
		{
			continue;
		}
		const FVector At = Car->GetComponentLocation() / Kaiju::Metre;
		FVector Out(LiesBeside, 0.0, 0.0);
		for (const FVector& Bone : Low)
		{
			const FVector Off(FVector2D(At - Bone), 0.0);
			Out = Off.SizeSquared() < Out.SizeSquared() ? Off : Out;
		}
		if (Out.Size() < LiesOn && Car->ComponentHasTag(TEXT("Car")))
		{
			Flatten(*Car, At);
		}
		else if (bLands && Out.Size() < LiesBeside)
		{
			Kick(*Car, Out.GetSafeNormal() * 6.0 + FVector(0, 0, 4.0));
		}
	}
}

void UKaijuCityEffects::BuryCars(const ADestructibleBuilding& Building)
{
	const FFallingPiece& Piece = Building.GetPiece();
	const double Reach = Piece.Reach();
	const FVector Middle(Piece.Hinge + Piece.Direction * Reach * 0.5, Building.GetGround() + 3.0);
	TArray<FOverlapResult> Under;
	GetWorld()->OverlapMultiByObjectType(Under, Middle * Kaiju::Metre, FVector(Piece.Direction, 0.0).ToOrientationQuat(), FCollisionObjectQueryParams(ECC_PhysicsBody),
		FCollisionShape::MakeBox(FVector(Reach * 0.5, Piece.HalfWidth, 5.0) * Kaiju::Metre));
	for (const FOverlapResult& One : Under)
	{
		if (One.GetActor() && One.GetComponent() && One.GetComponent()->IsSimulatingPhysics())
		{
			One.GetActor()->Destroy();
		}
	}
}

void UKaijuCityEffects::RattleWindows()
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (It->GetVelocity().Size2D() < GlassSpeed * Kaiju::Metre)
		{
			continue;
		}
		const FVector2D At = FVector2D(It->GetActorLocation()) / Kaiju::Metre;
		for (ADestructibleBuilding* Building : City->GetBuildings())
		{
			if (Building && Building->GetState() == EBuildingState::Intact && Building->GetWindows() <= 0.0 && Building->GetFootprint().Distance(At) < GlassReach)
			{
				Building->BreakWindows(0.4);
				const FVector Wall(Building->GetFootprint().Nearest(At), Building->GetGround() + 14.0);
				Effects->Burst(Data->Glass, Wall, 1.0, (FVector(At, Wall.Z) - Wall).GetSafeNormal() * 8.0);
				if (GlassRest <= 0.0)
				{
					Effects->Play(Data->GlassSounds.Sounds, Wall, 1.0);
					GlassRest = 0.25;
				}
			}
		}
	}
}

void UKaijuCityEffects::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (!Effects || !Data)
	{
		return;
	}
	GlassRest -= DeltaTime;
	RattleWindows();
	LoadAhead(DeltaTime);
	LieRest -= DeltaTime;
	if (LieRest <= 0.0)
	{
		LieRest = LieEvery;
		for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
		{
			if (It->GetData() && It->GetMonsterMovement()->GetFight().IsDown())
			{
				LieOnCars(**It, false);
			}
		}
	}

	for (FMark& One : Marks)
	{
		const ADestructibleBuilding* Building = One.Building.Get();
		if (!Building)
		{
			continue;
		}
		One.Shown = FMath::Min(1.0, One.Shown + DeltaTime / 0.7);
		const FBuildingFall& Fall = Building->GetFall();
		if (One.Paint.IsValid())
		{
			// Darker the nearer it comes.
			const double Near = FMath::Clamp(Fall.Angle / UE_DOUBLE_HALF_PI, 0.0, 1.0);
			One.Paint->SetScalarParameterValue(TEXT("Strength"), One.Shown * FMath::Lerp(0.62, 0.95, Near));
		}
		if (One.Sound.IsValid())
		{
			const FFallingPiece& Piece = Building->GetPiece();
			One.Sound->SetWorldLocation(FVector(Piece.Hinge + Piece.Direction * Piece.Length * 0.5 * FMath::Sin(Fall.Angle), Building->GetGround() + Piece.Cut) * Kaiju::Metre);
		}
		// It crumbles along the break while it goes.
		One.DustAt -= DeltaTime;
		if (One.DustAt <= 0.0)
		{
			One.DustAt = 0.22;
			const FVector2D Side(-Fall.Direction.Y, Fall.Direction.X);
			const FVector2D Edge = Building->GetPiece().Hinge + Side * Building->GetPiece().HalfWidth * Random.FRandRange(-0.9f, 0.9f);
			Effects->Burst(Data->Crumble, FVector(Edge, Building->GetGround() + Building->GetCut()), 0.35);
		}
	}

	for (int32 I = Clouds.Num() - 1; I >= 0; --I)
	{
		FCloud& One = Clouds[I];
		One.Age += DeltaTime;
		One.Next -= DeltaTime;
		if (One.Next <= 0.0)
		{
			// All of it at once, then less and less from between the pieces.
			const double Left = 1.0 - One.Age / CloudTime;
			One.Next = CloudEvery;
			const int32 Places = FMath::Clamp(FMath::RoundToInt(One.Reach / 24.0), 1, 5);
			const FVector Side(-One.Way.Y, One.Way.X, 0.0);
			for (int32 Place = 0; Place <= Places; ++Place)
			{
				// Out from under both sides, and up out of the middle.
				const FVector Along = One.Hinge + One.Way * One.Reach * (Place + Random.FRandRange(-0.3f, 0.3f)) / Places;
				const double Strength = One.Size * FMath::Lerp(0.35, 1.0, FMath::Max(Left, 0.0));
				const double Edge = One.HalfWidth * Random.FRandRange(0.8f, 1.1f);
				Effects->Burst(Data->Collapse, Along + Side * Edge, Strength, Side * 13.0);
				Effects->Burst(Data->Collapse, Along - Side * Edge, Strength, Side * -13.0);
				Effects->Burst(Data->Collapse, Along + FVector(0, 0, One.HalfWidth * Random.FRandRange(0.3f, 1.1f)), Strength * 0.6, FVector(0, 0, 9.0));
			}
		}
		if (One.Age >= CloudTime)
		{
			Clouds.RemoveAt(I);
		}
	}

	for (int32 I = Debris.Num() - 1; I >= 0; --I)
	{
		FDebris& One = Debris[I];
		UGeometryCollectionComponent* Pieces = One.Pieces.Get();
		One.Age += DeltaTime;
		if (!Pieces || One.Age > DebrisLife + SinkTime)
		{
			if (Pieces)
			{
				Pieces->GetOwner()->Destroy();
			}
			Debris.RemoveAt(I);
		}
		else if (One.Age > DebrisLife && !One.bSinking)
		{
			// Only what they rest on may change. Without any collision they would get new bodies, and the whole house would stand there again.
			One.bSinking = true;
			Pieces->SetCollisionResponseToChannel(ECC_WorldStatic, ECR_Ignore);
			Pieces->SetGravityGroupIndex(SinkGroup);
			const TArray<Chaos::FPhysicsObjectHandle> All = Pieces->GetAllPhysicsObjects();
			FPhysicsObjectExternalInterface::LockWrite(All)->WakeUp(All);
			One.Dust.Size *= SinkDust;
			Clouds.Add(One.Dust);
		}
	}
}

void UKaijuCityEffects::LoadAhead(double Dt)
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	NextLoad -= Dt;
	if (NextLoad > 0.0 || !City)
	{
		return;
	}
	NextLoad = LoadEvery;
	TArray<TPair<FVector2D, double>, TInlineAllocator<8>> Near;
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		// Where it is, and where it will be in a moment.
		const FVector2D At = FVector2D(It->GetFeet()) / Kaiju::Metre;
		Near.Emplace(At, LoadWithin);
		Near.Emplace(At + FVector2D(It->GetVelocity()) / Kaiju::Metre * 0.7, LoadWithin);
	}
	for (const ADestructibleBuilding* Building : City->GetBuildings())
	{
		if (Building && !Building->IsStanding() && Building->GetState() != EBuildingState::Rubble)
		{
			const FFallingPiece& Piece = Building->GetPiece();
			Near.Emplace(Piece.Hinge + Piece.Direction * Piece.Length * 0.5, Piece.Length * 0.5 + 10.0);
		}
	}
	TArray<const Nanite::FResources*> Wanted;
	for (const ADestructibleBuilding* Building : City->GetBuildings())
	{
		if (Building && Building->IsStanding() && Near.ContainsByPredicate([Building](const TPair<FVector2D, double>& One) { return Building->GetFootprint().Distance(One.Key) < One.Value; }))
		{
			for (const UStaticMesh* Mesh : { Building->Data->Damaged.Get(), Building->Data->Top.Get(), Building->Data->Stump.Get() })
			{
				if (Mesh && Mesh->HasValidNaniteData())
				{
					Wanted.AddUnique(Mesh->GetRenderData()->NaniteResourcesPtr.Get());
				}
			}
		}
	}
	ENQUEUE_RENDER_COMMAND(KaijuLoadAhead)([Wanted = MoveTemp(Wanted)](FRHICommandListImmediate&)
	{
		for (const Nanite::FResources* One : Wanted)
		{
			GetRendererModule().PrefetchNaniteResource(One, LoadFrames);
		}
	});
}

void UKaijuCityEffects::ForEachDebris(TFunctionRef<void(UGeometryCollectionComponent&)> Do) const
{
	for (const FDebris& One : Debris)
	{
		if (UGeometryCollectionComponent* Pieces = One.Pieces.Get())
		{
			Do(*Pieces);
		}
	}
}
