<template>
  <div class="restocking">
    <div class="page-header">
      <h2>Restocking</h2>
      <p>Recommended purchase orders based on forecasted demand and your budget</p>
    </div>

    <div v-if="loading" class="loading">Loading...</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-row">
          <label for="budget" class="budget-label">Budget</label>
          <input
            id="budget"
            v-model.number="budget"
            type="range"
            min="0"
            max="100000"
            step="500"
            class="budget-slider"
          />
          <div class="budget-figures">
            <div class="figure">
              <span class="figure-label">Selected</span>
              <span class="figure-value">{{ formatCurrency(budget) }}</span>
            </div>
            <div class="figure">
              <span class="figure-label">Remaining</span>
              <span class="figure-value">{{ formatCurrency(remainingBudget) }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Recommended Orders ({{ recommendations.length }})</h3>
          <button
            class="place-order-btn"
            :disabled="recommendations.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? 'Submitting...' : 'Place Order' }}
          </button>
        </div>

        <div v-if="successMessage" class="notice notice-success">{{ successMessage }}</div>
        <div v-if="submitError" class="notice notice-error">{{ submitError }}</div>

        <div v-if="recommendations.length === 0" class="empty-state">
          No restocking recommendations fit the selected budget.
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>SKU</th>
                <th>Item Name</th>
                <th class="num">On Hand</th>
                <th class="num">Forecasted Demand</th>
                <th class="num">Recommended Qty</th>
                <th class="num">Unit Cost</th>
                <th class="num">Line Total</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in recommendations" :key="line.sku">
                <td><strong>{{ line.sku }}</strong></td>
                <td>{{ line.name }}</td>
                <td class="num">{{ line.onHand.toLocaleString() }}</td>
                <td class="num">{{ line.forecastedDemand.toLocaleString() }}</td>
                <td class="num">{{ line.quantity.toLocaleString() }}</td>
                <td class="num">{{ formatCurrencyWithDecimals(line.unitCost, 'USD', 2) }}</td>
                <td class="num"><strong>{{ formatCurrencyWithDecimals(line.cost, 'USD', 2) }}</strong></td>
              </tr>
            </tbody>
            <tfoot>
              <tr class="totals-row">
                <td colspan="4"><strong>Totals</strong></td>
                <td class="num"><strong>{{ totalQuantity.toLocaleString() }}</strong></td>
                <td></td>
                <td class="num"><strong>{{ formatCurrencyWithDecimals(totalCost, 'USD', 2) }}</strong></td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const loading = ref(true)
    const error = ref(null)
    const demand = ref([])
    const inventory = ref([])

    const budget = ref(25000)
    const submitting = ref(false)
    const successMessage = ref('')
    const submitError = ref('')

    const loadData = async () => {
      try {
        loading.value = true
        error.value = null
        const [demandData, inventoryData] = await Promise.all([
          api.getDemandForecasts(),
          api.getInventory()
        ])
        demand.value = demandData
        inventory.value = inventoryData
      } catch (err) {
        error.value = 'Failed to load restocking data: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Candidate lines: demand rows joined to inventory by SKU where forecasted
    // demand exceeds stock on hand. The shortfall becomes the order quantity.
    const candidates = computed(() => {
      const bySku = new Map(inventory.value.map(item => [item.sku, item]))
      const lines = []
      for (const d of demand.value) {
        const item = bySku.get(d.item_sku)
        if (!item) continue
        const shortfall = d.forecasted_demand - item.quantity_on_hand
        if (shortfall <= 0) continue
        lines.push({
          sku: item.sku,
          name: item.name,
          onHand: item.quantity_on_hand,
          forecastedDemand: d.forecasted_demand,
          quantity: shortfall,
          unitCost: item.unit_cost,
          cost: shortfall * item.unit_cost,
          // Urgency: forecasted demand relative to current stock. Items with
          // little or no stock against high demand rank first (max avoids /0).
          urgency: d.forecasted_demand / Math.max(item.quantity_on_hand, 1)
        })
      }
      return lines
    })

    // Ranking + greedy fill: sort candidates by urgency (highest first), then
    // walk the list and take a line only if its full cost fits in what is
    // left of the budget. A line that does not fit is skipped, so cheaper,
    // less urgent lines further down can still be funded.
    const recommendations = computed(() => {
      const ranked = [...candidates.value].sort((a, b) => b.urgency - a.urgency)
      let remaining = budget.value
      const chosen = []
      for (const line of ranked) {
        if (line.cost <= remaining) {
          chosen.push(line)
          remaining -= line.cost
        }
      }
      return chosen
    })

    const totalCost = computed(() => recommendations.value.reduce((sum, l) => sum + l.cost, 0))
    const totalQuantity = computed(() => recommendations.value.reduce((sum, l) => sum + l.quantity, 0))
    const remainingBudget = computed(() => budget.value - totalCost.value)

    const placeOrder = async () => {
      if (recommendations.value.length === 0 || submitting.value) return
      submitting.value = true
      successMessage.value = ''
      submitError.value = ''
      const lines = recommendations.value
      try {
        // A single purchase order carries every recommended line as an item.
        const created = await api.createPurchaseOrder({
          supplier_name: 'Default Supplier',
          items: lines.map(line => ({
            item_sku: line.sku,
            quantity: line.quantity,
            unit_cost: line.unitCost
          }))
        })
        successMessage.value = `Order ${created.id} submitted with ${lines.length} item${lines.length === 1 ? '' : 's'}.`
      } catch (err) {
        submitError.value = 'Failed to submit purchase orders: ' + err.message
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadData)

    return {
      loading,
      error,
      budget,
      submitting,
      successMessage,
      submitError,
      recommendations,
      totalCost,
      totalQuantity,
      remainingBudget,
      placeOrder,
      formatCurrency,
      formatCurrencyWithDecimals
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
  padding: 1.25rem 1.5rem;
}

.budget-row {
  display: flex;
  align-items: center;
  gap: 1.5rem;
  flex-wrap: wrap;
}

.budget-label {
  font-weight: 600;
  color: #0f172a;
}

.budget-slider {
  flex: 1;
  min-width: 200px;
  accent-color: #0f172a;
}

.budget-figures {
  display: flex;
  gap: 2rem;
}

.figure {
  display: flex;
  flex-direction: column;
}

.figure-label {
  font-size: 0.75rem;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.figure-value {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
}

.num {
  text-align: right;
}

.totals-row td {
  border-top: 2px solid #e2e8f0;
  background: #f8fafc;
  color: #0f172a;
}

.place-order-btn {
  padding: 0.5rem 1.25rem;
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 6px;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  color: #64748b;
  cursor: not-allowed;
}

.notice {
  margin: 0 1.5rem 1rem;
  padding: 0.75rem 1rem;
  border-radius: 6px;
  font-size: 0.875rem;
}

.notice-success {
  background: #f0fdf4;
  color: #166534;
  border: 1px solid #bbf7d0;
}

.notice-error {
  background: #fef2f2;
  color: #991b1b;
  border: 1px solid #fecaca;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
}
</style>
