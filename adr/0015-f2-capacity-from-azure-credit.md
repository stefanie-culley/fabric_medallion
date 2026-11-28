# ADR 0015 — Small paid capacity (F2) from the Azure free credit, paused when idle

- **Status:** Accepted
- **Date:** 2026-11-28
- **Deciders:** Data team

## Context
The standard assumed the free 60-day Fabric trial ([08 Trial & cost](../standards/08-trial-and-cost.md)). On a new directory created through an Azure free account, Fabric refused the trial ("A Fabric trial isn't available for your account") even with every trial setting enabled. Microsoft doesn't document why ([research notes](../docs/research/fabric-trial-without-work-account.md)). The demo was needed quickly, with no out-of-pocket cost.

## Options considered
1. **Microsoft support request** to enable the trial: free, but could take days.
2. **Wait** 60–90 days for the directory to qualify: community advice only, too slow.
3. **F2 capacity on the Azure free subscription**: available immediately; charges come out of the $200 credit, not a card.

## Decision
- Use an **F2** Fabric capacity (`marketingdemo`, West US 3) on the **free** Azure subscription. Don't upgrade the subscription.
- Create it as the work account (`onmicrosoft.com`); a personal account can't create a capacity. The work account gets **Contributor** on the subscription.
- **Capacity overage: Off.**
- **Pause** the capacity whenever no one is working; resume before starting.
- Set the workspace **Spark session timeout to 5 minutes**.

## Consequences
- Cost is about $0.36 per hour while active, nothing while paused. You pay for running time, not for queries. Costs appear in Cost Management 8–24 hours later.
- The free credit expires 30 days after the Azure account was created. After that the capacity stops unless the subscription is upgraded to pay-as-you-go, which needs a new decision.
- F2 fits only **one Spark session at a time**. A second notebook fails with `TooManyRequestsForCapacity` until the first session ends. Stop sessions when done.
- Viewing Power BI reports outside My workspace still needs a Pro licence on F2; the 60-day Power BI trial covers that for now.
- Fabric items go inactive while the capacity is paused; Git integration keeps the work safe.
