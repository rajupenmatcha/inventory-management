# Plan: Restocking Tab

## Goal
Add a Restocking tab where the user sets a budget, gets demand-based restock recommendations, and places an order that then appears in Orders.

## Steps
1. **Restocking view.** New `client/src/views/Restocking.vue` and a nav link beside the existing tabs in `App.vue`.
2. **Budget slider.** Range input bound to a ref; shows the selected amount and the remaining budget as items are chosen.
3. **Recommendations.** Load `/api/demand` and `/api/inventory`. Rank items where forecasted demand exceeds quantity on hand, then fill the budget greedily by `unit_cost`.
4. **Place Order button.** Calls `api.createPurchaseOrder` for each selected item, then shows a confirmation.
5. **Backend endpoint.** Add `POST /api/purchase-orders` to `server/main.py` using the existing `CreatePurchaseOrderRequest` model. Orders are kept in memory, so they reset on restart.
6. **Orders tab.** Add a "Submitted Orders" section in `Orders.vue` that lists purchase orders with a lead time: `expected_delivery_date` minus `created_date`.
7. **Tests.** Add backend tests in `tests/backend/` for the new POST route and the budget cap.

## Open points
- Which unit price to use for the budget (inventory `unit_cost` is the current assumption).
- Whether one order covers all items or one order per supplier.
- Default lead time when a supplier date is missing.

## Notes
- `api.js` already defines `createPurchaseOrder`, but no server route exists yet, so step 5 is required.
- `Backlog` already uses `has_purchase_order`, so the new orders should feed into that flag.
- Questions for these open points will be asked with AskUserQuestion once work starts.
