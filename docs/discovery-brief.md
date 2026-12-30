# Discovery brief: Harbor Trust dispute operations

> The customer is simulated. The numbers marked **assumed** are placeholders, not findings.

## The problem
An analyst handling a card dispute looks in three systems (cards, CRM, shipping), copies the facts
into a case note, and asks a reviewer to decide. The looking-up is slow and repetitive. The deciding
is the part that needs a person.

## Who is involved
| Person | Wants | Worries about |
|---|---|---|
| Dispute analyst | Less copying between screens | Being blamed for the AI's mistakes |
| Reviewer | Complete, trustworthy case notes | Approving something without noticing |
| Head of operations | Shorter time to resolution | A rollout that disrupts the team |
| Risk and compliance | A record of who decided and why | AI moving money |

## Scope of the first release
**In:** not received, duplicate and fraud disputes on card payments; evidence gathering; a cited
recommendation; human decision; credit; audit trail.

**Out:** automatic approval, chargebacks to the card network, letters to customers.

## How we will know it works
| Measure | Today | Target |
|---|---|---|
| Analyst time per dispute | 25 min (assumed) | under 5 min |
| Wrongful credit recommendations in evals | n/a | 0 |
| Reviewer disagrees with the agent | n/a | under 10%, and every case is read |

The audit trail records the recommendation next to each human decision, so the last measure comes
for free.

## Questions I would ask the customer first
1. Show me the last five disputes you handled. Where did you get stuck?
2. Which wrong outcome hurts more: paying one we should not, or denying one we should pay?
3. Who can say no to this project, and what would they need to see?
4. How often are the three systems down, or missing records?
5. What may leave your network? May a model provider see transaction data?
