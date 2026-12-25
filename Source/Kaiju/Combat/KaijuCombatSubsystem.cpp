#include "Combat/KaijuCombatSubsystem.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "City/MooredShip.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/OverlapResult.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/HitRules.h"

namespace
{
	/** m/s */
	constexpr double WaveSpeed = 150.0;
	/** Anything heavier than a car is thrown less. */
	constexpr double CarMass = 1500.0;
	constexpr int32 MostCracks = 16;
	/** How fast two bodies that overlap part, in m/s */
	constexpr double FastestPush = 30.0;
	/** Two grabs at once: both are open this long, and part this fast. */
	constexpr double ClashTime = 0.5;
	constexpr double ClashSpeed = 12.0;
	/** Seconds someone is open whose rival struggled free */
	constexpr double TornLoose = 0.5;
	/** A rival held back by a building this far from where it should be, in metres, is torn loose. */
	constexpr double LongestArm = 26.0;

	struct FContact
	{
		AMonsterCharacter* Attacker;
		AMonsterCharacter* Victim;
		const FMonsterStrike* Strike;
		FStrikeOutcome Outcome;
	};

	FFighter SnapshotOf(const AMonsterCharacter& Monster)
	{
		const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
		FFighter Fighter = Movement.GetFight().Snapshot(Movement.GetFightStats(), Monster.GetData()->Mass, Movement.GetMoveState().Gear);
		Fighter.Might *= Monster.IsEnraged() ? 1.0 + Movement.GetFightStats().RageBonus : 1.0;
		return Fighter;
	}

	/** m/s of the blow itself, before the masses count */
	double SpeedOf(const AMonsterCharacter& Monster, const FMonsterStrike& Strike)
	{
		const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
		// A boulder is as fast as it is right now; a ram as fast as it came running.
		const double Run = Strike.FullSpeed > 0.f ? FMath::Max(0.0, Movement.GetForwardSpeed())
			: FMath::Max3(Movement.GetFight().RunSpeed, Movement.GetForwardSpeed(), (double)Strike.LungeSpeed);
		return Strike.Speed + Strike.RunningShare * Run;
	}

	/** A point on the line from its hindquarters to its chest, in metres. */
	FVector2D Along(const AMonsterCharacter& Monster, double Distance)
	{
		return FVector2D(Monster.GetActorLocation() / Kaiju::Metre + Monster.GetActorForwardVector() * Distance);
	}

	bool AtSameHeight(const AMonsterCharacter& A, const AMonsterCharacter& B)
	{
		const double Between = (B.GetFeet().Z - A.GetFeet().Z) / Kaiju::Metre;
		return Between < A.GetData()->Height && -Between < B.GetData()->Height;
	}
}

TStatId UKaijuCombatSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuCombatSubsystem, STATGROUP_Tickables);
}

void UKaijuCombatSubsystem::Join(AMonsterCharacter& Monster)
{
	Monster.GetMonsterMovement()->OnMove.AddWeakLambda(this, [this, Who = TWeakObjectPtr<AMonsterCharacter>(&Monster)](EMonsterMove Move, EMoveNews What)
	{
		if (Who.IsValid())
		{
			OnMove.Broadcast(*Who, Move, What);
		}
	});
	Monster.GetMonsterMovement()->OnCrash.AddWeakLambda(this, [this, Who = TWeakObjectPtr<AMonsterCharacter>(&Monster)](const FMonsterCrash& Crash)
	{
		if (!Who.IsValid())
		{
			return;
		}
		if (UKaijuCitySubsystem* City = Crash.Building ? GetWorld()->GetSubsystem<UKaijuCitySubsystem>() : nullptr)
		{
			const double Mass = Who->GetData()->Mass;
			FBuildingHit Blow;
			Blow.Direction = Crash.Direction;
			Blow.Damage = KaijuRules::DamageToBuilding(Crash.Speed, Mass);
			Blow.Push = KaijuRules::LaunchSpeed(Crash.Speed, Mass, 1.0);
			Blow.Height = FMath::Max(0.0, Who->GetActorLocation().Z / Kaiju::Metre - Crash.Building->GetGround());
			// Nothing weak still stands after a giant went through it.
			// Who was thrown may still get it on the head; who goes through it on its own feet is out on the other side in time.
			City->Hit(*Crash.Building, Blow, Crash.bThrough && Crash.Building->GetClassOf() == EBuildingClass::Weak, Crash.bThrown ? nullptr : Who.Get());
		}
		if (AMooredShip* Ship = Cast<AMooredShip>(Crash.Thing))
		{
			Ship->Strike(Who->GetActorLocation() / Kaiju::Metre, Crash.Direction, KaijuRules::LaunchSpeed(Crash.Speed, Who->GetData()->Mass, 1.0));
		}
		if (!Crash.bThrown)
		{
			return;
		}
		FKaijuHitEvent Event;
		Event.Victim = Who;
		Event.bCrash = true;
		Event.Outcome.Damage = KaijuRules::CrashDamage(Crash.Speed);
		if (Event.Outcome.Damage > 0.0)
		{
			Deal(nullptr, *Who, Event.Outcome.Damage);
			OnHit.Broadcast(Event);
		}
	});
}

void UKaijuCombatSubsystem::Crush(AMonsterCharacter& Monster, double Damage, const FVector2D& Direction)
{
	if (!Monster.GetMonsterMovement()->Pin(Direction))
	{
		return;
	}
	Deal(nullptr, Monster, Damage);
	FKaijuHitEvent Event;
	Event.Victim = &Monster;
	Event.bCrushed = true;
	Event.Outcome.Damage = Damage;
	OnHit.Broadcast(Event);
}

void UKaijuCombatSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	TArray<AMonsterCharacter*> Monsters;
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (It->GetData())
		{
			Monsters.Add(*It);
		}
	}

	KeepApart(Monsters, DeltaTime);

	// Look at everyone before touching anyone.
	TArray<FContact> Contacts;
	TArray<TPair<AMonsterCharacter*, const FMonsterStrike*>> Striking;
	TArray<AMonsterCharacter*> Slides;
	TArray<FGrab> Grabs;
	for (AMonsterCharacter* Attacker : Monsters)
	{
		UMonsterMovementComponent& Movement = *Attacker->GetMonsterMovement();
		const FMonsterFight& Fight = Movement.GetFight();
		const FMonsterStrike* Strike = Fight.Strike(Movement.GetFightStats());
		const bool bWave = Movement.TakeWave();
		if (!Movement.TakeStriking() || !Strike)
		{
			continue;
		}
		const FFighter Me = SnapshotOf(*Attacker);
		if (bWave)
		{
			StartWave(*Attacker, *Strike, Me.Force);
		}
		const EMoveKind Kind = Movement.GetFightStats().KindOf(Fight.Move);
		if (Kind == EMoveKind::Blows)
		{
			Striking.Emplace(Attacker, Strike);
		}
		else if (Kind == EMoveKind::Landslide && bWave)
		{
			Slides.Add(Attacker);
		}
		const bool bGrabs = Kind == EMoveKind::Hurl || Kind == EMoveKind::Drag;
		for (AMonsterCharacter* Victim : Monsters)
		{
			const FVector2D ToVictim = FVector2D(Victim->GetActorLocation() - Attacker->GetActorLocation()) / Kaiju::Metre;
			const FVector2D Middle = Along(*Attacker, 0.0);
			const FVector2D ToTail = Along(*Victim, -Victim->GetData()->Back) - Middle;
			const FVector2D ToFront = Along(*Victim, Victim->GetData()->Front) - Middle;
			const double Facing = Movement.GetMoveState().Yaw;
			if (Victim == Attacker || !AtSameHeight(*Attacker, *Victim)
				|| !KaijuRules::ReachesBody(*Strike, ToTail, ToFront, Facing, Victim->GetData()->Radius))
			{
				continue;
			}
			FFighter It = SnapshotOf(*Victim);
			It.OffFront = KaijuRules::OffFront(Victim->GetMonsterMovement()->GetMoveState().Yaw, -ToVictim);
			// Hands that just closed on nothing don't catch her as she lands, and there is no getting hold of a rolling boulder.
			if (bGrabs && !It.bGone)
			{
				if (Victim->GetMonsterMovement()->GetFight().CanBeGrabbed() && !It.bSafe && !Victim->GetMonsterMovement()->IsRolling() && !Fight.Struck.Contains(Victim->GetUniqueID()))
				{
					Grabs.Add({ Attacker, Victim });
				}
				continue;
			}
			if (!Movement.MarkStruck(Victim->GetUniqueID()))
			{
				continue;
			}
			const FVector2D Forward(FRotator(0.0, Facing, 0.0).Vector());
			const FVector2D Direction = Strike->bAllAround ? ToVictim.GetSafeNormal() : (ToVictim.GetSafeNormal() + Forward).GetSafeNormal();
			Contacts.Add({ Attacker, Victim, Strike,
				KaijuRules::ResolveStrike(Me, It, *Strike, SpeedOf(*Attacker, *Strike), Direction.IsZero() ? Forward : Direction) });
		}
	}

	for (const FContact& Contact : Contacts)
	{
		if (!Contact.Outcome.bDodged)
		{
			Contact.Attacker->GetMonsterMovement()->ScaleSpeed(Contact.Strike->SpeedKept);
			Contact.Attacker->GetMonsterMovement()->MarkConnected();
		}
	}
	for (const FContact& Contact : Contacts)
	{
		UMonsterMovementComponent& Victim = *Contact.Victim->GetMonsterMovement();
		if (Contact.Outcome.bDodged)
		{
			Victim.TakeHit(Contact.Outcome);
			continue;
		}
		const EMonsterMove Move = Contact.Attacker->GetMonsterMovement()->GetFight().Move;
		Deal(Contact.Attacker, *Contact.Victim, Contact.Outcome.Damage);
		Victim.TakeHit(Contact.Outcome);
		Victim.AddPause(Contact.Outcome.Pause);
		Contact.Attacker->GetMonsterMovement()->AddPause(Contact.Outcome.Pause);

		FKaijuHitEvent Event;
		Event.Attacker = Contact.Attacker;
		Event.Victim = Contact.Victim;
		Event.Outcome = Contact.Outcome;
		Event.Move = Move;
		OnHit.Broadcast(Event);
	}
	for (const FContact& Contact : Contacts)
	{
		// Unless the same moment already knocked it over.
		UMonsterMovementComponent& Attacker = *Contact.Attacker->GetMonsterMovement();
		if (Contact.Outcome.Backfire > 0.0 && Attacker.GetFight().IsOnOwnFeet())
		{
			Attacker.Rebound(Contact.Outcome.Backfire, Contact.Outcome.BackfireVelocity);
		}
	}
	ApplyGrabs(Grabs);
	RunGrips(Monsters);

	// What a blow reaches besides the rival, hit or miss.
	if (UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>())
	{
		const auto Strike = [City](AMonsterCharacter& Who, FMonsterStrike Blow)
		{
			const FFighter Me = SnapshotOf(Who);
			for (float& Damage : Blow.Damage)
			{
				Damage *= Me.Might;
			}
			City->StrikeBuildings(Who, Blow, SpeedOf(Who, Blow) * Me.Force);
		};
		for (const TPair<AMonsterCharacter*, const FMonsterStrike*>& One : Striking)
		{
			Strike(*One.Key, *One.Value);
		}
		for (AMonsterCharacter* One : Slides)
		{
			// First what was damaged before, and then what stands close is hit like everyone else there.
			const FMonsterSpecial& Special = One->GetMonsterMovement()->GetFightStats().Ultimate;
			City->ToppleDamaged(FVector2D(One->GetFeet()) / Kaiju::Metre, Special.Within, Special.Push);
			Strike(*One, Special.Strike);
		}
	}

	RunWaves(DeltaTime);
}

void UKaijuCombatSubsystem::Deal(AMonsterCharacter* Attacker, AMonsterCharacter& Victim, double Damage)
{
	// Who lies there beaten is no use to anyone.
	const bool bCounts = Victim.GetMonsterMovement()->GetFight().State != EMonsterState::Fallen;
	Victim.Hurt(Damage);
	const auto Fill = [Damage](AMonsterCharacter& Monster, bool bDealt)
	{
		const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
		if (Movement.GetUnchained() <= 0.0 && !Movement.GetFight().Doing(Movement.GetFightStats(), EMoveKind::Landslide))
		{
			Monster.SetUltimate(Monster.GetUltimate() + KaijuRules::UltimateGain(Movement.GetFightStats(), Damage, bDealt));
		}
	};
	if (bCounts)
	{
		Fill(Victim, false);
		if (Attacker)
		{
			Fill(*Attacker, true);
		}
	}
}

void UKaijuCombatSubsystem::ApplyGrabs(TConstArrayView<FGrab> Grabs)
{
	// Whoever was hit in the same moment never closes its hands.
	TArray<FGrab> Holds;
	for (const FGrab& Grab : Grabs)
	{
		const UMonsterMovementComponent& Movement = *Grab.Attacker->GetMonsterMovement();
		if (Movement.GetFight().Move == EMonsterMove::Grab && Movement.GetFight().State == EMonsterState::Attacking && Grab.Victim->GetMonsterMovement()->GetFight().CanBeGrabbed())
		{
			Holds.Add(Grab);
		}
	}
	for (const FGrab& Hold : Holds)
	{
		UMonsterMovementComponent& Hands = *Hold.Attacker->GetMonsterMovement();
		UMonsterMovementComponent& Victim = *Hold.Victim->GetMonsterMovement();
		if (Holds.ContainsByPredicate([&](const FGrab& Other) { return Other.Attacker == Hold.Victim && Other.Victim == Hold.Attacker; }))
		{
			// Both at once: neither gets anything.
			const FVector Back = (Hold.Attacker->GetActorLocation() - Hold.Victim->GetActorLocation()).GetSafeNormal2D();
			Hands.Rebound(ClashTime, Back * ClashSpeed);
			continue;
		}
		if (Hands.GetRival() || !Victim.GetFight().CanBeGrabbed())
		{
			continue;
		}
		Hands.Catch(*Hold.Victim);
		if (Hands.GetFightStats().Grab.Kind == EMoveKind::Drag)
		{
			FKaijuHitEvent Event;
			Event.Attacker = Hold.Attacker;
			Event.Victim = Hold.Victim;
			Event.Move = EMonsterMove::Grab;
			Event.Outcome.Damage = Hands.GetFightStats().Grab.Strike.DamageAt(0) * SnapshotOf(*Hold.Attacker).Might;
			Event.Outcome.Pause = KaijuRules::HitPause(Event.Outcome.Damage);
			Deal(Hold.Attacker, *Hold.Victim, Event.Outcome.Damage);
			Hands.AddPause(Event.Outcome.Pause);
			Victim.AddPause(Event.Outcome.Pause);
			OnHit.Broadcast(Event);
		}
	}
}

void UKaijuCombatSubsystem::RunGrips(TConstArrayView<AMonsterCharacter*> Monsters)
{
	for (AMonsterCharacter* Attacker : Monsters)
	{
		UMonsterMovementComponent& Hands = *Attacker->GetMonsterMovement();
		AMonsterCharacter* Rival = Hands.GetRival();
		const bool bThrows = Hands.TakeThrows();
		if (!Rival)
		{
			continue;
		}
		UMonsterMovementComponent& Victim = *Rival->GetMonsterMovement();
		const bool bHeld = Victim.GetHolder() == Attacker && Victim.GetFight().State == EMonsterState::Held;
		if (bThrows && bHeld)
		{
			Throw(*Attacker, *Rival);
		}
		else if (!bHeld || !Hands.GetFight().IsGripping(Hands.GetFightStats()))
		{
			if (Victim.GetHolder() == Attacker)
			{
				Victim.BeLetGo();
			}
			Hands.LoseGrip(TornLoose);
		}
		else if (Victim.GetTornFrom() > LongestArm)
		{
			// Something solid holds it back.
			Hands.EndHold();
		}
	}
	for (AMonsterCharacter* Monster : Monsters)
	{
		UMonsterMovementComponent& Movement = *Monster->GetMonsterMovement();
		if (Movement.GetFight().State == EMonsterState::Held && !(Movement.GetHolder() && Movement.GetHolder()->GetMonsterMovement()->GetRival() == Monster))
		{
			Movement.BeLetGo();
		}
	}
}

void UKaijuCombatSubsystem::Throw(AMonsterCharacter& Attacker, AMonsterCharacter& Victim)
{
	UMonsterMovementComponent& Hands = *Attacker.GetMonsterMovement();
	const FMonsterSpecial& Special = Hands.GetFightStats().Grab;
	const FFighter Me = SnapshotOf(Attacker);
	const bool bLifted = Special.Kind == EMoveKind::Hurl;
	const FVector Way(bLifted ? Hands.GetAim() : FVector2D(FRotator(0.0, Hands.GetMoveState().Yaw, 0.0).Vector()), 0.0);
	const double Speed = Special.Strike.Speed + Special.Strike.RunningShare * FMath::Max(0.0, Hands.GetForwardSpeed());
	const double Angle = FMath::DegreesToRadians(Special.Strike.LaunchAngle);

	FKaijuHitEvent Event;
	Event.Attacker = &Attacker;
	Event.Victim = &Victim;
	Event.Move = EMonsterMove::Grab;
	// Her bite has already hurt.
	Event.Outcome.Damage = bLifted ? Special.Strike.DamageAt(0) * Me.Might : 0.0;
	Event.Outcome.Pause = bLifted ? KaijuRules::HitPause(Event.Outcome.Damage) : 0.0;
	Event.Outcome.Reaction = EHitReaction::Launch;
	Event.Outcome.bDropsGears = true;
	Event.Outcome.Velocity = (Way * FMath::Cos(Angle) + FVector::UpVector * FMath::Sin(Angle)) * KaijuRules::LaunchSpeed(Speed * Me.Force, Me.Mass, Victim.GetData()->Mass);

	UMonsterMovementComponent& Thrown = *Victim.GetMonsterMovement();
	Thrown.BeLetGo();
	Hands.LoseGrip(0.0);
	Deal(&Attacker, Victim, Event.Outcome.Damage);
	Thrown.TakeHit(Event.Outcome);
	Thrown.AddPause(Event.Outcome.Pause);
	Hands.AddPause(Event.Outcome.Pause);
	OnHit.Broadcast(Event);
}

void UKaijuCombatSubsystem::KeepApart(TConstArrayView<AMonsterCharacter*> Monsters, double Dt)
{
	const auto Flying = [](const AMonsterCharacter& Monster)
	{
		const FMonsterFight& Fight = Monster.GetMonsterMovement()->GetFight();
		return Fight.State == EMonsterState::Launched && !Fight.bTouchedDown;
	};
	for (int32 I = 0; I < Monsters.Num(); ++I)
	{
		for (int32 J = I + 1; J < Monsters.Num(); ++J)
		{
			AMonsterCharacter& A = *Monsters[I];
			AMonsterCharacter& B = *Monsters[J];
			// A thrown body has its own rules, and has to be able to leave.
			const bool bHeld = A.GetMonsterMovement()->GetRival() == &B || B.GetMonsterMovement()->GetRival() == &A;
			if (Flying(A) || Flying(B) || bHeld || !AtSameHeight(A, B))
			{
				continue;
			}
			const UMonsterData& DataA = *A.GetData();
			const UMonsterData& DataB = *B.GetData();
			// Turning into someone shoves, it doesn't jump.
			const FVector2D Out = KaijuRules::KeepApart(Along(A, -DataA.Back), Along(A, DataA.Front), DataA.Radius,
				Along(B, -DataB.Back), Along(B, DataB.Front), DataB.Radius).GetClampedToMaxSize(FastestPush * Dt);
			if (Out.IsNearlyZero(0.001))
			{
				continue;
			}
			const double ShareA = DataB.Mass / (DataA.Mass + DataB.Mass);
			A.GetMonsterMovement()->PushOut(Out * ShareA);
			B.GetMonsterMovement()->PushOut(-Out * (1.0 - ShareA));
		}
	}
}

void UKaijuCombatSubsystem::StartWave(const AMonsterCharacter& Monster, const FMonsterStrike& Strike, double Force)
{
	FWave Wave;
	Wave.Origin = Monster.GetFeet() + Monster.GetActorForwardVector() * (Strike.bAllAround ? 0.0 : Strike.Reach * 0.5) * Kaiju::Metre;
	Wave.Radius = Strike.WaveRadius * Force;
	Wave.Lift = Strike.WaveLift;

	TArray<FOverlapResult> Near;
	GetWorld()->OverlapMultiByObjectType(Near, Wave.Origin, FQuat::Identity, FCollisionObjectQueryParams(ECC_PhysicsBody),
		FCollisionShape::MakeSphere(Wave.Radius * Kaiju::Metre));
	for (const FOverlapResult& Overlap : Near)
	{
		if (Overlap.GetComponent() && Overlap.GetComponent()->IsSimulatingPhysics())
		{
			Wave.Ahead.AddUnique(Overlap.GetComponent());
		}
	}
	CrackStreet(Wave.Origin, Wave.Radius * 0.25);
	OnWave.Broadcast(Wave.Origin, Wave.Radius);
	Waves.Add(MoveTemp(Wave));
}

void UKaijuCombatSubsystem::RunWaves(double Dt)
{
	for (FWave& Wave : Waves)
	{
		Wave.Time += Dt;
		for (int32 I = Wave.Ahead.Num() - 1; I >= 0; --I)
		{
			UPrimitiveComponent* Thing = Wave.Ahead[I].Get();
			const FVector Out = Thing ? Thing->GetComponentLocation() - Wave.Origin : FVector::ZeroVector;
			const double Distance = Out.Size2D() / Kaiju::Metre;
			if (Thing && Distance > Wave.Time * WaveSpeed)
			{
				continue;
			}
			if (Thing)
			{
				const double Fade = FMath::Clamp(1.0 - Distance / Wave.Radius, 0.0, 1.0);
				const double Heavy = FMath::Clamp(FMath::Pow(CarMass / FMath::Max(1.0, (double)Thing->GetMass()), 0.25), 0.5, 1.0);
				const FVector Throw = (FVector::UpVector + Out.GetSafeNormal2D() / 3.0) * Wave.Lift * Fade * Heavy * Kaiju::Metre;
				Thing->WakeRigidBody();
				Thing->AddImpulse(Throw, NAME_None, true);
				Thing->AddAngularImpulseInRadians(FRandomStream(NextSeed++).VRand() * 1.5 * Fade, NAME_None, true);
			}
			Wave.Ahead.RemoveAtSwap(I);
		}
	}
	Waves.RemoveAll([](const FWave& Wave) { return Wave.Ahead.IsEmpty(); });
}

void UKaijuCombatSubsystem::CrackStreet(const FVector& Origin, double Radius)
{
	if (IsRunningDedicatedServer())
	{
		return;
	}
	if (Cracks.Num() >= MostCracks)
	{
		if (AActor* Oldest = Cracks[0].Get())
		{
			Oldest->Destroy();
		}
		Cracks.RemoveAt(0);
	}

	// Dark splinters running outwards: a stand-in until there are real street materials.
	AActor* Actor = GetWorld()->SpawnActor<AActor>();
	UInstancedStaticMeshComponent* Lines = NewObject<UInstancedStaticMeshComponent>(Actor);
	Actor->SetRootComponent(Lines);
	Lines->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube")));
	UMaterialInstanceDynamic* Paint = UMaterialInstanceDynamic::Create(LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial")), Lines);
	Paint->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.01f, 0.01f, 0.01f));
	Lines->SetMaterial(0, Paint);
	Lines->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Lines->SetWorldLocation(Origin);
	Lines->RegisterComponent();

	FRandomStream Random(NextSeed++);
	for (int32 I = 0; I < 14; ++I)
	{
		const FRotator Way(0.0, I * 360.0 / 14.0 + Random.FRandRange(-10.f, 10.f), 0.0);
		const double Length = Radius * Random.FRandRange(0.5f, 1.f);
		Lines->AddInstance(FTransform(Way, Way.Vector() * Length * 0.5 * Kaiju::Metre, FVector(Length, Random.FRandRange(0.3f, 0.9f), 0.04)));
	}
	Cracks.Add(Actor);
}
