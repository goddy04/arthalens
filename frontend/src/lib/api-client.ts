export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface ApiEnvelope<T> {
  data: T;
  meta: {
    timestamp: string;
  };
}

export interface DetailedHealthResponse {
  data: {
    status: "ok" | "degraded";
    database: {
      status: "ok" | "unreachable";
      name?: string;
      version?: string;
    };
  };
  meta: {
    timestamp: string;
  };
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface ReadinessData {
  monthly_surplus_inr: string;
  total_monthly_emi_inr: string;
  savings_rate_pct: string | null;
  emergency_fund_months: string | null;
  debt_to_income_pct: string | null;
  has_high_interest_debt: boolean;
  readiness_status:
    | "ready"
    | "needs_emergency_fund"
    | "high_debt_warning"
    | "negative_surplus";
  guidance: string[];
}

export interface ProfileBundle {
  profile: {
    date_of_birth: string | null;
    dependants_count: number;
    monthly_income_inr: string;
    monthly_expenses_inr: string;
    current_savings_inr: string;
    emergency_fund_inr: string;
    expected_income_growth_pct: string;
    tax_slab_pct: string;
    investment_experience: "beginner" | "intermediate" | "advanced";
    privacy_ai_mode:
      | "anonymized_cloud"
      | "ratio_only_cloud"
      | "local_only"
      | "disabled";
  };
  readiness: ReadinessData;
  risk_assessment: {
    id: string;
    capacity_score: number;
    attitude_score: number;
    final_risk_score: number;
    risk_category: string;
    assessed_at: string;
    explanation?: string;
  } | null;
}

export interface LiabilityItem {
  id: string;
  liability_type: string;
  lender_name: string | null;
  outstanding_principal_inr: string;
  interest_rate_pct: string;
  monthly_emi_inr: string;
  remaining_months: number | null;
  updated_at: string;
}

export interface RiskQuestion {
  id: string;
  dimension: "capacity" | "attitude";
  prompt: string;
  options: { value: number; label: string }[];
}

export interface GoalScenario {
  label: "conservative" | "moderate" | "aggressive";
  assumed_annual_return_pct: string;
  required_monthly_sip_inr: string;
  projected_corpus_at_capacity_inr: string;
  funding_gap_inr: string;
}

export interface FinancialGoalItem {
  id: string;
  name: string;
  goal_category: string;
  target_amount_today_inr: string;
  inflation_rate_pct: string;
  target_date: string;
  horizon_bucket: "short" | "medium" | "long";
  horizon_overridden: boolean;
  horizon_guidance: string;
  months_remaining: number;
  current_saved_inr: string;
  monthly_contribution_capacity_inr: string;
  expected_return_pct?: string | null;
  // 5 Independent Corpus-Based Metrics + Goal Progress
  current_corpus_inr?: string;
  total_invested_inr?: string;
  valuation_status?: "current" | "outdated" | "unavailable" | "partial_unavailable";
  valuation_warning?: string | null;
  monthly_contribution_inr?: string;
  active_sips_count?: number;
  assumed_return_pct?: string;
  expected_return_source?: "user_custom" | "model_default";
  required_monthly_sip_inr?: string;
  monthly_gap_inr?: string;
  monthly_gap_status?: "achieved" | "shortfall" | "on_target" | "surplus";
  projected_corpus_inr?: string;
  projected_vs_target_delta_inr?: string;
  goal_progress_pct?: string;
  is_goal_achieved?: boolean;
  progress_status?: "achieved" | "on_track" | "partial_shortfall" | "needs_action";
  action_plan?: string;
  // Legacy aliases
  paying_right_now_inr?: string;
  actual_current_value_inr?: string | null;
  linked_investments_count?: number;
  priority: "essential" | "important" | "aspirational";
  status: string;
  inflation_adjusted_target_inr: string;
  scenarios: GoalScenario[];
  disclaimer: string;
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, message: string, code = "API_ERROR") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  retryOnAuth = true,
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCookie("csrf_token");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (response.status === 401 && retryOnAuth && !path.startsWith("/api/v1/auth/")) {
    const refreshRes = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });
    if (refreshRes.ok) {
      return apiRequest<T>(path, options, false);
    }
  }

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail?.message ?? body?.error?.message ?? "Request failed.";
    const code = detail?.code ?? body?.error?.code ?? "API_ERROR";
    throw new ApiError(response.status, message, code);
  }
  return (body as ApiEnvelope<T>).data;
}

export async function fetchDetailedHealth(): Promise<DetailedHealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/health/detailed`, {
    method: "GET",
    credentials: "include",
    cache: "no-store",
  });
  return (await response.json()) as DetailedHealthResponse;
}

export const authApi = {
  register: (payload: { email: string; password: string; full_name: string }) =>
    apiRequest<UserPublic>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    apiRequest<UserPublic>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logout: () => apiRequest<{ logged_out: boolean }>("/api/v1/auth/logout", { method: "POST" }),
  me: () => apiRequest<UserPublic>("/api/v1/auth/me"),
};

export const profileApi = {
  get: () => apiRequest<ProfileBundle>("/api/v1/profile"),
  update: (payload: ProfileBundle["profile"]) =>
    apiRequest<ProfileBundle>("/api/v1/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  listLiabilities: () => apiRequest<LiabilityItem[]>("/api/v1/profile/liabilities"),
  addLiability: (payload: {
    liability_type: string;
    lender_name?: string;
    outstanding_principal_inr: string;
    interest_rate_pct: string;
    monthly_emi_inr: string;
  }) =>
    apiRequest<LiabilityItem>("/api/v1/profile/liabilities", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteLiability: (id: string) =>
    apiRequest<{ deleted: boolean }>(`/api/v1/profile/liabilities/${id}`, {
      method: "DELETE",
    }),
  getRiskQuestionnaire: () =>
    apiRequest<RiskQuestion[]>("/api/v1/profile/risk-questionnaire"),
  submitRiskAssessment: (answers: Record<string, number>) =>
    apiRequest<NonNullable<ProfileBundle["risk_assessment"]>>(
      "/api/v1/profile/risk-assessment",
      {
        method: "POST",
        body: JSON.stringify({ answers }),
      },
    ),
};

export const goalsApi = {
  list: () => apiRequest<FinancialGoalItem[]>("/api/v1/goals"),
  create: (payload: {
    name: string;
    goal_category: string;
    target_amount_today_inr: string;
    inflation_rate_pct: string;
    target_date: string;
    current_saved_inr: string;
    monthly_contribution_capacity_inr: string;
    priority: "essential" | "important" | "aspirational";
  }) =>
    apiRequest<FinancialGoalItem>("/api/v1/goals", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  update: (
    id: string,
    payload: {
      name?: string;
      goal_category?: string;
      target_amount_today_inr?: string;
      inflation_rate_pct?: string;
      target_date?: string;
      current_saved_inr?: string;
      monthly_contribution_capacity_inr?: string;
      expected_return_pct?: string | null;
      clear_expected_return?: boolean;
      priority?: "essential" | "important" | "aspirational";
      status?: "active" | "achieved" | "paused";
    },
  ) =>
    apiRequest<FinancialGoalItem>(`/api/v1/goals/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  delete: (id: string) =>
    apiRequest<{ deleted: boolean }>(`/api/v1/goals/${id}`, {
      method: "DELETE",
    }),
};

export interface MFSchemeSummary {
  amfi_scheme_code: string;
  scheme_name: string;
  amc_name: string | null;
  sebi_category: string | null;
  sebi_sub_category: string | null;
  plan_type: string;
  option_type: string;
  latest_nav: string | null;
  latest_nav_date: string | null;
  freshness: "current" | "delayed" | "stale";
  expense_ratio_pct: string | null;
  tax_category: string;
  isin_growth: string | null;
}

export interface MFMetrics {
  as_of_date?: string;
  cagr_1y: string | null;
  cagr_3y: string | null;
  cagr_5y: string | null;
  cagr_10y: string | null;
  rolling_3y_min: string | null;
  rolling_3y_median: string | null;
  rolling_3y_max?: string | null;
  std_dev_3y: string | null;
  sharpe_3y: string | null;
  sortino_3y: string | null;
  max_drawdown_5y: string | null;
}

export interface MFDetailBundle {
  scheme: MFSchemeSummary & {
    aum_crores: string | null;
    fund_managers: string[] | null;
    launch_date: string | null;
    riskometer: string | null;
    exit_load_text: string | null;
  };
  metrics: MFMetrics | null;
  tax_rule: {
    tax_category: string;
    ltcg_holding_months: number | null;
    stcg_rate_pct: string | null;
    ltcg_rate_pct: string | null;
    ltcg_annual_exemption_inr: string | null;
    taxed_at_slab: boolean;
    notes: string;
  } | null;
}

export interface MFHoldingsBundle {
  available: boolean;
  disclosure_month: string | null;
  top10_concentration_pct: string | null;
  holdings: {
    instrument_isin: string | null;
    instrument_name: string;
    asset_class: string;
    sector: string | null;
    credit_rating: string | null;
    weight_pct: string;
  }[];
  sector_allocation: { sector: string; weight_pct: string }[];
  message?: string;
}

export interface MFCompareResponse {
  funds: {
    scheme: MFSchemeSummary;
    metrics: MFMetrics | null;
    holdings_available: boolean;
    suitability_notes: string[];
  }[];
  pairwise_overlap: {
    scheme_a: string;
    scheme_b: string;
    overlap_pct: string | null;
    common_holdings_count: number;
    top_common_holdings: {
      instrument_name: string;
      weight_a_pct: string;
      weight_b_pct: string;
      overlap_contribution_pct: string;
    }[];
    note: string;
  }[];
  disclaimer: string;
}

export const mfApi = {
  syncAmfi: () =>
    apiRequest<{ status: string; schemes_upserted: number; rows_rejected: number }>(
      "/api/v1/mutual-funds/sync-amfi",
      { method: "POST" },
    ),
  getFilters: () =>
    apiRequest<{
      total_schemes: number;
      categories: string[];
      amcs: string[];
      last_sync: { status: string; records_processed: number; completed_at: string | null } | null;
    }>("/api/v1/mutual-funds/filters"),
  list: (params: {
    q?: string;
    category?: string;
    amc?: string;
    plan?: string;
    option?: string;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return apiRequest<{
      items: MFSchemeSummary[];
      total: number;
      page: number;
      page_size: number;
    }>(`/api/v1/mutual-funds?${qs.toString()}`);
  },
  getDetail: (schemeCode: string) =>
    apiRequest<MFDetailBundle>(`/api/v1/mutual-funds/${encodeURIComponent(schemeCode)}`),
  getNavHistory: (schemeCode: string, period: "1y" | "3y" | "5y" | "10y" | "max" = "5y") =>
    apiRequest<{ scheme_code: string; period: string; points: { date: string; nav: string }[] }>(
      `/api/v1/mutual-funds/${encodeURIComponent(schemeCode)}/nav-history?period=${period}`,
    ),
  getHoldings: (schemeCode: string) =>
    apiRequest<MFHoldingsBundle>(
      `/api/v1/mutual-funds/${encodeURIComponent(schemeCode)}/holdings`,
    ),
  uploadHoldings: async (schemeCode: string, file: File, disclosureMonth: string) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("disclosure_month", disclosureMonth);
    return apiRequest<{ scheme_code: string; disclosure_month: string; holdings_imported: number }>(
      `/api/v1/mutual-funds/${encodeURIComponent(schemeCode)}/upload-holdings`,
      { method: "POST", body: formData },
    );
  },
  compare: (schemeCodes: string[]) =>
    apiRequest<MFCompareResponse>("/api/v1/mutual-funds/compare", {
      method: "POST",
      body: JSON.stringify({ scheme_codes: schemeCodes }),
    }),
};

export interface CandidateFundMetrics {
  amc_name: string | null;
  latest_nav: string | null;
  latest_nav_date: string | null;
  expense_ratio_pct?: string | null;
  aum_crores?: string | null;
  cagr_1y: string | null;
  cagr_3y: string | null;
  cagr_5y: string | null;
  sharpe_3y: string | null;
  sortino_3y?: string | null;
  std_dev_3y: string | null;
  max_drawdown_5y: string | null;
}

export interface RollingWindowSummary {
  window_years: number;
  window_count: number;
  avg_pct: string;
  median_pct: string;
  best_pct: string;
  worst_pct: string;
  std_dev_pct: string;
  positive_pct: string;
  benchmark_beat_pct: string | null;
}

export interface FundEvaluationBreakdown {
  category_model: string;
  category_model_label: string;
  overall_score: string;
  category_rank: number;
  peer_count: number;
  data_sufficiency: "high" | "moderate" | "limited" | "insufficient";
  weight_coverage_pct: string;
  history_years: string;
  history_start_date: string | null;
  as_of_date: string | null;
  data_source: string;
  benchmark_name: string | null;
  metric_contributions: {
    metric: string;
    label: string;
    raw_value: number | null;
    unit: string;
    direction: "higher_better" | "lower_better";
    weight_pct: number;
    normalized_score: number | null;
    weighted_contribution: number | null;
    status: "available" | "unavailable";
  }[];
  rolling_summary: {
    rolling_1y?: RollingWindowSummary | null;
    rolling_3y?: RollingWindowSummary | null;
    rolling_5y?: RollingWindowSummary | null;
    tracking_error_3y?: string | null;
    tracking_difference_3y?: string | null;
    benchmark_alpha_3y?: string | null;
  };
  strengths: string[];
  weaknesses: string[];
  data_limitation_note: string | null;
}

export interface OtherGoalInvestment {
  asset_type: "mutual_fund" | "stock" | string;
  scheme_code: string | null;
  stock_symbol: string | null;
  name: string;
  category: string | null;
  invested_amount_inr: string;
  current_value_inr: string | null;
  valuation_status?: "current" | "outdated" | "unavailable";
  valuation_as_of?: string | null;
  active_sip_monthly_inr?: string;
  transaction_count: number;
}

export interface GoalFeasibilityItem {
  goal_id: string | null;
  goal_name: string;
  horizon_bucket: "short" | "medium" | "long";
  target_date: string;
  months_remaining: number;
  target_amount_today_inr: string;
  inflation_adjusted_target_inr: string;
  // 5 Independent Corpus-Based Metrics + Goal Progress
  current_corpus_inr?: string;
  linked_investments_market_value_inr?: string;
  total_invested_inr?: string;
  valuation_status?: "current" | "outdated" | "unavailable" | "partial_unavailable";
  valuation_warning?: string | null;
  monthly_contribution_inr?: string;
  active_sips_count?: number;
  assumed_return_pct: string;
  expected_return_source?: "user_custom" | "model_default";
  required_monthly_sip_inr: string;
  monthly_gap_inr?: string;
  monthly_gap_status?: "achieved" | "shortfall" | "on_target" | "surplus";
  projected_corpus_inr: string;
  projected_corpus_from_existing_inr?: string;
  projected_corpus_from_sips_inr?: string;
  projected_vs_target_delta_inr?: string;
  goal_progress_pct?: string;
  is_goal_achieved?: boolean;
  // Legacy aliases
  allocated_monthly_sip_inr: string;
  paying_now_monthly_inr?: string;
  actual_invested_total_inr?: string;
  actual_current_value_inr?: string | null;
  total_invested_over_horizon_inr?: string;
  shortfall_inr: string;
  extra_monthly_sip_needed_inr: string;
  achievement_pct: string;
  is_enough?: boolean;
  status: "achieved" | "on_track" | "partial_shortfall" | "needs_action";
  action_plan: string;
  other_investments?: OtherGoalInvestment[];
}

export interface RecommendationLineItem {
  id: string;
  goal_id: string | null;
  goal_name: string;
  horizon_bucket: "short" | "medium" | "long";
  asset_class: "equity" | "debt" | "hybrid" | "gold";
  sebi_category: string;
  candidate_scheme_code: string | null;
  candidate_scheme_name: string | null;
  candidate_metrics?: CandidateFundMetrics | null;
  allocation_pct: string;
  monthly_amount_inr: string;
  actual_invested_inr?: string;
  actual_current_value_inr?: string | null;
  actual_valuation_status?: "current" | "outdated" | "unavailable";
  active_sip_monthly_inr?: string;
  actual_txn_count?: number;
  rationale: string[];
  risks: string[];
  evaluation?: FundEvaluationBreakdown | null;
  alternatives: {
    scheme_code: string;
    scheme_name: string;
    amc_name: string;
    latest_nav: string;
    cagr_3y?: string | null;
    cagr_5y?: string | null;
    overall_score?: string | null;
    category_rank?: number | null;
    rolling_3y_median?: string | null;
  }[];
}

export interface PairwiseOverlapEntry {
  scheme_a_code: string;
  scheme_a_name: string;
  scheme_a_amc: string | null;
  scheme_b_code: string;
  scheme_b_name: string;
  scheme_b_amc: string | null;
  same_amc: boolean;
  status: "computed" | "unavailable";
  overlap_pct: string | null;
  overlap_level: "low" | "moderate" | "high" | "unavailable";
  common_stocks_count: number;
  common_stocks: {
    security_key: string;
    isin: string | null;
    instrument_name: string;
    sector: string;
    market_cap_bucket: string;
    weight_a_pct: string;
    weight_b_pct: string;
    overlap_contribution_pct: string;
    combined_portfolio_exposure_pct: string;
  }[];
  unavailable_reason: string | null;
}

export interface CombinedStockExposure {
  security_key: string;
  isin: string | null;
  instrument_name: string;
  sector: string;
  market_cap_bucket: string;
  combined_portfolio_exposure_pct: string;
  funds_holding_count: number;
  fund_breakdown: {
    scheme_code: string;
    scheme_name: string;
    fund_holding_weight_pct: string;
    portfolio_contribution_pct: string;
  }[];
}

export interface PortfolioDiversificationReport {
  status:
    | "well_diversified"
    | "moderate_overlap"
    | "high_concentration"
    | "partial_data"
    | "unavailable";
  confidence: "high" | "moderate" | "low" | "unavailable";
  summary: string;
  methodology: Record<string, string>;
  fund_count: number;
  funds_with_holdings_count: number;
  holdings_coverage_pct: string;
  average_pairwise_overlap_pct: string | null;
  highest_overlapping_pair: {
    scheme_a_code: string;
    scheme_a_name: string;
    scheme_b_code: string;
    scheme_b_name: string;
    overlap_pct: string;
    common_stocks_count: number;
    same_amc: boolean;
  } | null;
  pairwise_matrix: PairwiseOverlapEntry[];
  common_holdings_across_funds: CombinedStockExposure[];
  top_combined_holdings: CombinedStockExposure[];
  repeated_stock_exposure_pct: string | null;
  stock_concentration_hhi: string | null;
  sector_analysis: {
    combined_sectors: {
      sector: string;
      portfolio_weight_pct: string;
      equity_share_pct: string | null;
      benchmark_weight_pct: string | null;
      vs_benchmark_pct: string | null;
      is_disproportionate: boolean;
    }[];
    per_fund_sectors: {
      scheme_code: string;
      scheme_name: string;
      portfolio_weight_pct: string;
      holdings_available: boolean;
      sectors: { sector: string; weight_pct: string }[];
    }[];
    highest_sector: {
      sector: string;
      portfolio_weight_pct: string;
      equity_share_pct: string | null;
    } | null;
    disproportionate_sectors: {
      sector: string;
      portfolio_weight_pct: string;
      equity_share_pct: string | null;
      vs_benchmark_pct: string | null;
    }[];
    benchmark_name: string;
  };
  market_cap_exposure: {
    combined: {
      large_pct: string;
      mid_pct: string;
      small_pct: string;
      unclassified_pct: string;
    };
    per_fund: {
      scheme_code: string;
      scheme_name: string;
      sebi_category: string;
      portfolio_weight_pct: string;
      holdings_available: boolean;
      large_pct: string;
      mid_pct: string;
      small_pct: string;
      unclassified_pct: string;
    }[];
    methodology: string;
  };
  overall_asset_exposure: {
    equity_pct: string;
    debt_pct: string;
    cash_pct: string;
    gold_pct: string;
    other_pct: string;
    unclassified_pct: string;
    per_fund: {
      scheme_code: string;
      scheme_name: string;
      sebi_category: string;
      portfolio_weight_pct: string;
      holdings_available: boolean;
      equity_pct: string;
      debt_pct: string;
      cash_pct: string;
      gold_pct: string;
      other_pct: string;
      unclassified_pct: string;
    }[];
  };
  amc_summary: {
    distinct_amcs: number;
    amc_breakdown: {
      amc_name: string;
      fund_count: number;
      portfolio_weight_pct: string;
    }[];
  };
  fund_holdings_status: {
    scheme_code: string;
    scheme_name: string;
    amc_name: string | null;
    sebi_category: string;
    portfolio_weight_pct: string;
    holdings_available: boolean;
    freshness: "current" | "delayed" | "stale" | "unavailable";
    age_days: number | null;
    disclosure_month: string | null;
    data_source: string | null;
    last_updated: string | null;
    total_disclosed_weight_pct: string;
    missing_weight_rows: number;
  }[];
  warnings: string[];
  portfolio_selection?: {
    composite_score: string;
    component_scores: Record<string, string>;
    combinations_evaluated: number;
    slots_adjusted_for_diversification: number;
    selection_summary: string;
    rejected_candidates_count: number;
    rejected_candidates: {
      slot_id: string;
      sebi_category: string;
      scheme_code: string;
      scheme_name: string;
      amc_name: string | null;
      reasons: string[];
    }[];
    methodology: {
      weights_pct: Record<string, number>;
      amc_policy: string;
      quality_guardrail: string;
    };
  };
  by_goal?: Record<string, PortfolioDiversificationReport>;
}

export interface PortfolioRecommendationBundle {
  id: string;
  is_hypothetical: true;
  version_number: number;
  is_active_plan: boolean;
  readiness_status: string;
  risk_category_used: string;
  monthly_investable_inr: string;
  target_asset_allocation: Record<string, string>;
  projections: Record<
    string,
    {
      assumed_cagr_pct: string;
      total_invested_5y_inr: string;
      projected_value_5y_inr: string;
      total_invested_10y_inr: string;
      projected_value_10y_inr: string;
    }
  >;
  goal_feasibility?: GoalFeasibilityItem[];
  portfolio_diversification?: PortfolioDiversificationReport | null;
  guidance_notes: string[];
  items: RecommendationLineItem[];
  created_at: string;
  disclaimer: string;
}

export const plannerApi = {
  generate: () =>
    apiRequest<PortfolioRecommendationBundle>("/api/v1/planner/generate", {
      method: "POST",
    }),
  list: () => apiRequest<PortfolioRecommendationBundle[]>("/api/v1/planner/recommendations"),
};

export interface PortfolioListItem {
  id: string;
  name: string;
  description: string | null;
  is_default: boolean;
  created_at: string;
}

export interface PortfolioHoldingItem {
  holding_id: string;
  scheme_code: string;
  scheme_name: string;
  amc_name: string | null;
  sebi_sub_category: string | null;
  plan_type: string;
  tax_category: string;
  total_units: string | null;
  avg_cost_price: string | null;
  valuation_mode: "manual" | "nav";
  manual_current_value_inr: string | null;
  latest_nav: string | null;
  latest_nav_date: string | null;
  freshness: "current" | "delayed" | "stale";
  invested_amount_inr: string;
  current_value_inr: string | null;
  unrealized_gain_inr: string | null;
  absolute_return_pct: string | null;
  xirr_pct: string | null;
}

export interface PortfolioSummaryBundle {
  portfolio: { id: string; name: string };
  is_actual_holdings: true;
  summary: {
    total_invested_inr: string;
    current_value_inr: string;
    unrealized_gain_inr: string;
    realized_gain_inr: string;
    absolute_return_pct: string | null;
    xirr_pct: string | null;
    active_monthly_sip_inr: string;
    holdings_count: number;
    allocation_by_tax_category: Record<string, string>;
  };
  holdings: PortfolioHoldingItem[];
}

export interface PortfolioTransactionItem {
  id: string;
  scheme_code: string;
  scheme_name: string;
  goal_id?: string | null;
  goal_name?: string | null;
  txn_type: string;
  txn_date: string;
  units: string | null;
  price_per_unit: string | null;
  gross_amount_inr: string;
  charges_inr: string;
  entry_source: string;
  notes: string | null;
}

export interface SipPlanItem {
  id: string;
  scheme_code: string;
  scheme_name: string;
  goal_id?: string | null;
  goal_name?: string | null;
  amount_inr: string;
  monthly_equivalent_inr?: string;
  day_of_month: number;
  frequency: "monthly" | "weekly" | "quarterly" | string;
  start_date: string;
  end_date?: string | null;
  status: "active" | "paused" | "cancelled";
}

export interface WatchlistEntry {
  id: string;
  scheme_code: string;
  scheme_name: string;
  sebi_sub_category: string | null;
  latest_nav: string | null;
  latest_nav_date: string | null;
  thesis_notes: string | null;
}

export const portfolioApi = {
  list: () => apiRequest<PortfolioListItem[]>("/api/v1/portfolios"),
  getSummary: (portfolioId: string) =>
    apiRequest<PortfolioSummaryBundle>(`/api/v1/portfolios/${portfolioId}/summary`),
  listTransactions: (portfolioId: string) =>
    apiRequest<PortfolioTransactionItem[]>(`/api/v1/portfolios/${portfolioId}/transactions`),
  addTransaction: (
    portfolioId: string,
    payload: {
      scheme_code: string;
      goal_id?: string | null;
      txn_type: "buy" | "sell" | "sip" | "switch_in" | "switch_out" | "dividend_reinvest";
      txn_date: string;
      gross_amount_inr?: string;
      units?: string;
      price_per_unit?: string;
      manual_current_value_inr?: string;
      charges_inr?: string;
      notes?: string;
    },
  ) =>
    apiRequest<{ id: string; scheme_code: string; goal_id?: string | null; gross_amount_inr: string }>(
      `/api/v1/portfolios/${portfolioId}/transactions`,
      { method: "POST", body: JSON.stringify(payload) },
    ),
  updateTransaction: (
    portfolioId: string,
    txnId: string,
    payload: {
      goal_id?: string | null;
      clear_goal?: boolean;
      txn_type?: "buy" | "sell" | "sip" | "switch_in" | "switch_out" | "dividend_reinvest";
      txn_date?: string;
      gross_amount_inr?: string;
      units?: string;
      price_per_unit?: string;
      clear_units?: boolean;
      charges_inr?: string;
      notes?: string;
    },
  ) =>
    apiRequest<PortfolioTransactionItem>(
      `/api/v1/portfolios/${portfolioId}/transactions/${txnId}`,
      { method: "PATCH", body: JSON.stringify(payload) },
    ),
  updateHoldingValuation: (
    portfolioId: string,
    holdingId: string,
    payload: {
      valuation_mode: "manual" | "nav";
      manual_current_value_inr?: string;
    },
  ) =>
    apiRequest<{
      holding_id: string;
      valuation_mode: "manual" | "nav";
      current_value_inr: string | null;
      unrealized_gain_inr: string | null;
      xirr_pct: string | null;
    }>(`/api/v1/portfolios/${portfolioId}/holdings/${holdingId}/valuation`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteTransaction: (portfolioId: string, txnId: string) =>
    apiRequest<{ deleted: boolean }>(`/api/v1/portfolios/${portfolioId}/transactions/${txnId}`, {
      method: "DELETE",
    }),
  listSips: (portfolioId: string) =>
    apiRequest<SipPlanItem[]>(`/api/v1/portfolios/${portfolioId}/sips`),
  createSip: (
    portfolioId: string,
    payload: {
      scheme_code: string;
      goal_id?: string | null;
      amount_inr: string;
      day_of_month: number;
      frequency?: "monthly" | "weekly" | "quarterly";
      start_date: string;
      end_date?: string | null;
    },
  ) =>
    apiRequest<{ id: string; status: string }>(`/api/v1/portfolios/${portfolioId}/sips`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSipStatus: (
    portfolioId: string,
    sipId: string,
    status: "active" | "paused" | "cancelled",
  ) =>
    apiRequest<{ id: string; status: string }>(
      `/api/v1/portfolios/${portfolioId}/sips/${sipId}`,
      { method: "PATCH", body: JSON.stringify({ status }) },
    ),
  updateSip: (
    portfolioId: string,
    sipId: string,
    payload: {
      status?: "active" | "paused" | "cancelled";
      amount_inr?: string;
      day_of_month?: number;
      frequency?: "monthly" | "weekly" | "quarterly";
      end_date?: string | null;
      clear_end_date?: boolean;
      goal_id?: string | null;
      clear_goal?: boolean;
    },
  ) =>
    apiRequest<{ id: string; status: string }>(
      `/api/v1/portfolios/${portfolioId}/sips/${sipId}`,
      { method: "PATCH", body: JSON.stringify(payload) },
    ),
  listWatchlist: () => apiRequest<WatchlistEntry[]>("/api/v1/portfolios/watchlists/items"),
  addWatchlist: (payload: { scheme_code: string; thesis_notes?: string }) =>
    apiRequest<{ id: string; scheme_code: string }>("/api/v1/portfolios/watchlists/items", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteWatchlist: (id: string) =>
    apiRequest<{ deleted: boolean }>(`/api/v1/portfolios/watchlists/items/${id}`, {
      method: "DELETE",
    }),
};

export interface StockSummaryItem {
  nse_symbol: string;
  company_name: string;
  sector: string | null;
  industry: string | null;
  market_cap_crores: string | null;
  market_cap_bucket: string | null;
  latest_price: string | null;
  latest_price_date: string | null;
  freshness: "current" | "delayed" | "stale";
}

export interface StockAnnouncementItem {
  id: string;
  nse_symbol?: string | null;
  exchange?: string;
  headline: string;
  category: string | null;
  is_corporate_action: boolean;
  published_at: string;
  attachment_url: string | null;
}

export interface StockDetailBundle {
  stock: StockSummaryItem;
  fundamentals: {
    period_type: string;
    period_end_date: string;
    revenue_cr: string | null;
    net_profit_cr: string | null;
    operating_cash_flow_cr: string | null;
    free_cash_flow_cr: string | null;
    total_debt_cr: string | null;
    eps: string | null;
    pe_ratio: string | null;
    pb_ratio: string | null;
    roe_pct: string | null;
    roce_pct: string | null;
    debt_to_equity: string | null;
    dividend_yield_pct: string | null;
    promoter_holding_pct: string | null;
    institutional_holding_pct: string | null;
  } | null;
  red_flags: {
    code: string;
    severity: "info" | "warning" | "critical";
    title: string;
    reasoning: string;
    what_to_check: string;
  }[];
  price_history: { date: string; nav: string }[];
  announcements: StockAnnouncementItem[];
}

export const stocksApi = {
  list: (q?: string) =>
    apiRequest<StockSummaryItem[]>(`/api/v1/stocks${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  getDetail: (symbol: string) =>
    apiRequest<StockDetailBundle>(`/api/v1/stocks/${encodeURIComponent(symbol)}`),
  refresh: (symbol: string) =>
    apiRequest<{ nse_symbol: string; latest_price: string | null }>(
      `/api/v1/stocks/${encodeURIComponent(symbol)}/refresh`,
      { method: "POST" },
    ),
  syncNseAnnouncements: () =>
    apiRequest<{ announcements_parsed: number }>("/api/v1/stocks/sync-nse-announcements", {
      method: "POST",
    }),
  recentAnnouncements: () =>
    apiRequest<StockAnnouncementItem[]>("/api/v1/stocks/announcements/recent"),
};

export interface MonitoringHealthBundle {
  as_of_date?: string;
  health_score: number;
  findings: { type: string; severity: string; message: string }[];
  allocation_drift: Record<
    string,
    { actual_pct: string; target_pct: string; drift_pct: string }
  >;
  rebalance_actions: {
    asset_bucket: string;
    actual_pct: string;
    target_pct: string;
    drift_pct: string;
    suggested_delta_inr: string;
    action_label: string;
  }[];
  new_alerts_created?: number;
  disclaimer?: string;
}

export interface PortfolioAlertItem {
  id: string;
  alert_type: string;
  severity: "info" | "warning" | "critical";
  title: string;
  what_happened: string;
  occurred_at: string;
  why_it_matters: string;
  potential_impact: string;
  recommended_investigation: string;
  data_reliability: string;
  status: "open" | "acknowledged" | "snoozed" | "resolved";
  snoozed_until: string | null;
  created_at: string;
}

export const monitoringApi = {
  runCheck: (portfolioId: string) =>
    apiRequest<MonitoringHealthBundle>(`/api/v1/monitoring/${portfolioId}/run-check`, {
      method: "POST",
    }),
  getHealth: (portfolioId: string) =>
    apiRequest<MonitoringHealthBundle | null>(`/api/v1/monitoring/${portfolioId}/health`),
  listAlerts: (status = "all", severity = "all") =>
    apiRequest<PortfolioAlertItem[]>(
      `/api/v1/alerts?status=${encodeURIComponent(status)}&severity=${encodeURIComponent(severity)}`,
    ),
  updateAlert: (
    alertId: string,
    payload: { status: "open" | "acknowledged" | "snoozed" | "resolved"; snooze_days?: number },
  ) =>
    apiRequest<{ id: string; status: string }>(`/api/v1/alerts/${alertId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listNotifications: () =>
    apiRequest<{
      unread_count: number;
      items: { id: string; title: string; body: string; is_read: boolean; created_at: string }[];
    }>("/api/v1/notifications"),
  markAllRead: () =>
    apiRequest<{ marked_read: boolean }>("/api/v1/notifications/mark-all-read", {
      method: "POST",
    }),
};

export interface AIMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  verified_tool_data: Record<string, unknown>;
  citations: { source: string; type: string }[];
  provider_used: string | null;
  privacy_mode_applied: string | null;
  created_at: string;
}

export interface ResearchReportItem {
  id: string;
  entity_type?: string;
  entity_ref?: string | null;
  query_topic: string;
  verified_facts: { fact: string; source: string; url: string }[];
  third_party_opinions: { opinion: string; source: string; url: string }[];
  conflicting_or_stale_findings: string[];
  ai_interpretation_md: string;
  confidence_level: string;
  generated_at: string;
}

export const aiApi = {
  providerStatus: () =>
    apiRequest<{
      configured_mode: string;
      user_privacy_mode: string;
      providers: Record<string, { configured: boolean; model?: string; privacy: string }>;
    }>("/api/v1/ai/providers/status"),
  listConversations: () =>
    apiRequest<{ id: string; title: string; updated_at: string }[]>("/api/v1/ai/conversations"),
  createConversation: (title = "Wealth Assistant Chat") =>
    apiRequest<{ id: string; title: string }>("/api/v1/ai/conversations", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  listMessages: (convId: string) =>
    apiRequest<AIMessageItem[]>(`/api/v1/ai/conversations/${convId}/messages`),
  sendMessage: (convId: string, content: string) =>
    apiRequest<AIMessageItem>(`/api/v1/ai/conversations/${convId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }),
  listMemories: () =>
    apiRequest<{ id: string; memory_key: string; memory_value: string; consent_given_at: string }[]>(
      "/api/v1/ai/memories",
    ),
  addMemory: (memory_key: string, memory_value: string) =>
    apiRequest<{ id: string; memory_key: string; memory_value: string }>("/api/v1/ai/memories", {
      method: "POST",
      body: JSON.stringify({ memory_key, memory_value }),
    }),
  deleteMemory: (id: string) =>
    apiRequest<{ deleted: boolean }>(`/api/v1/ai/memories/${id}`, { method: "DELETE" }),
};

export const researchApi = {
  generate: (payload: {
    entity_type: "mutual_fund" | "stock" | "topic";
    entity_ref?: string;
    query_topic: string;
  }) =>
    apiRequest<ResearchReportItem>("/api/v1/research/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  list: () => apiRequest<ResearchReportItem[]>("/api/v1/research/reports"),
};

export const reportsApi = {
  capitalGains: () =>
    apiRequest<{
      as_of_date: string;
      open_fifo_lots: {
        scheme_code: string;
        scheme_name: string;
        tax_category: string;
        acquired_date: string;
        holding_days: number;
        remaining_units: string;
        cost_basis_inr: string;
        estimated_gain_inr: string | null;
        tax_classification: string;
      }[];
      disclaimer: string;
    }>("/api/v1/reports/capital-gains"),
  portfolioCsvUrl: () => `${API_BASE_URL}/api/v1/reports/portfolio-summary?format=csv`,
};
