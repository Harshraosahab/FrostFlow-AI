import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { FilterDropdown } from "../components/FilterDropdown";
import { RefreshIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { PriorityBadge } from "../components/PriorityBadge";
import { ReliefMap } from "../components/ReliefMap";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  CATEGORY_OPTIONS,
  PRIORITY_OPTIONS,
  REQUEST_STATUS_OPTIONS,
  formatCategory,
  formatDateTime,
  shortId,
} from "../data/constants";
import {
  fetchGeoHotspots,
  fetchGeoLocations,
  fetchGeoMapData,
  fetchGeoOverview,
  geocodeLocation,
  verifyRequestLocation,
} from "../services/geoService";
import workspace from "../styles/workspace.module.css";
import styles from "./GeographicIntelligencePage.module.css";

const PRECISION_OPTIONS = [
  { value: "exact", label: "Exact (building / shelter)" },
  { value: "locality", label: "Locality / town" },
  { value: "city", label: "City / municipality" },
  { value: "district", label: "District / region" },
];

export function GeographicIntelligencePage() {
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [locationFilter, setLocationFilter] = useState("");
  const [debouncedLocation, setDebouncedLocation] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const [regionalSearch, setRegionalSearch] = useState("");
  const [selectedLocationKey, setSelectedLocationKey] = useState(null);

  const [overview, setOverview] = useState(null);
  const [locationsData, setLocationsData] = useState(null);
  const [hotspotsData, setHotspotsData] = useState(null);
  const [mapData, setMapData] = useState(null);

  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [bannerMessage, setBannerMessage] = useState("");

  // Geocoding & Verification Modal State
  const [verifyingRequest, setVerifyingRequest] = useState(null);
  const [geocodeQuery, setGeocodeQuery] = useState("");
  const [geocodeLoading, setGeocodeLoading] = useState(false);
  const [geocodeResult, setGeocodeResult] = useState(null);
  const [geocodeError, setGeocodeError] = useState("");
  const [selectedCandidateIdx, setSelectedCandidateIdx] = useState(null);
  const [manualMode, setManualMode] = useState(false);
  const [manualLat, setManualLat] = useState("");
  const [manualLon, setManualLon] = useState("");
  const [manualPrecision, setManualPrecision] = useState("city");
  const [savingLocation, setSavingLocation] = useState(false);
  const [saveError, setSaveError] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedLocation(locationFilter.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [locationFilter]);

  const queryParams = useMemo(() => {
    const params = {};
    if (priorityFilter !== "ALL") params.priority = priorityFilter;
    if (categoryFilter !== "ALL") params.category = categoryFilter;
    if (statusFilter !== "ALL") params.status = statusFilter;
    if (debouncedLocation) params.location = debouncedLocation;
    if (startDate) params.start_date = startDate;
    if (endDate) params.end_date = endDate;
    return params;
  }, [
    priorityFilter,
    categoryFilter,
    statusFilter,
    debouncedLocation,
    startDate,
    endDate,
  ]);

  const loadGeoIntelligence = useCallback(
    async (signal) => {
      setIsLoading(true);
      setLoadError("");
      try {
        const [ovRes, locRes, hsRes, mapRes] = await Promise.all([
          fetchGeoOverview(queryParams, { signal }),
          fetchGeoLocations(queryParams, { signal }),
          fetchGeoHotspots(queryParams, { signal }),
          fetchGeoMapData(queryParams, { signal }),
        ]);

        if (signal?.aborted) return;

        setOverview(ovRes);
        setLocationsData(locRes);
        setHotspotsData(hsRes);
        setMapData(mapRes);

        setSelectedLocationKey((prevKey) => {
          const allLocs = locRes?.locations || [];
          if (prevKey && allLocs.some((item) => item.location_key === prevKey)) {
            return prevKey;
          }
          const firstMarker = mapRes?.markers?.[0]?.location_key;
          return firstMarker || allLocs[0]?.location_key || null;
        });
      } catch (err) {
        if (
          signal?.aborted ||
          err.name === "AbortError" ||
          err.code === "request_aborted"
        ) {
          return;
        }
        setLoadError(
          err.message || "Unable to load geographic intelligence from the backend."
        );
      } finally {
        if (!signal?.aborted) {
          setIsLoading(false);
        }
      }
    },
    [queryParams]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadGeoIntelligence(controller.signal);
    return () => controller.abort();
  }, [loadGeoIntelligence]);

  const markersByKey = useMemo(() => {
    const map = new Map();
    for (const marker of mapData?.markers || []) {
      map.set(marker.location_key, marker);
    }
    return map;
  }, [mapData]);

  const hotspotsByKey = useMemo(() => {
    const map = new Map();
    for (const hs of hotspotsData?.hotspots || []) {
      map.set(hs.location_key, hs);
    }
    return map;
  }, [hotspotsData]);

  const selectedRegion = useMemo(() => {
    if (!selectedLocationKey) return null;
    return (
      (locationsData?.locations || []).find(
        (loc) => loc.location_key === selectedLocationKey
      ) || null
    );
  }, [locationsData, selectedLocationKey]);

  const selectedMarker = selectedLocationKey
    ? markersByKey.get(selectedLocationKey) || null
    : null;
  const selectedHotspot = selectedLocationKey
    ? hotspotsByKey.get(selectedLocationKey) || null
    : null;

  const filteredLocations = useMemo(() => {
    const all = locationsData?.locations || [];
    const term = regionalSearch.trim().toLowerCase();
    if (!term) return all;
    return all.filter(
      (item) =>
        item.display_name.toLowerCase().includes(term) ||
        item.location_key.toLowerCase().includes(term)
    );
  }, [locationsData, regionalSearch]);

  const handleResetFilters = () => {
    setPriorityFilter("ALL");
    setCategoryFilter("ALL");
    setStatusFilter("ALL");
    setLocationFilter("");
    setDebouncedLocation("");
    setStartDate("");
    setEndDate("");
  };

  const openVerificationModal = (reqItem) => {
    setVerifyingRequest(reqItem);
    setGeocodeQuery(reqItem.location_text || "");
    setGeocodeResult(null);
    setGeocodeError("");
    setSelectedCandidateIdx(null);
    setManualMode(false);
    setManualLat("");
    setManualLon("");
    setManualPrecision("city");
    setSaveError("");
  };

  const closeVerificationModal = () => {
    if (savingLocation) return;
    setVerifyingRequest(null);
  };

  const handleRunGeocodeLookup = async (event) => {
    event?.preventDefault();
    const cleaned = geocodeQuery.trim();
    if (cleaned.length < 2) {
      setGeocodeError("Enter at least 2 characters to look up a location.");
      return;
    }
    setGeocodeLoading(true);
    setGeocodeError("");
    setGeocodeResult(null);
    setSelectedCandidateIdx(null);
    try {
      const response = await geocodeLocation(cleaned);
      setGeocodeResult(response);
      if (response.status === "resolved" && response.candidates.length === 1) {
        setSelectedCandidateIdx(0);
      }
    } catch (err) {
      setGeocodeError(err.message || "Geocoding lookup failed.");
    } finally {
      setGeocodeLoading(false);
    }
  };

  const handleSaveVerification = async () => {
    if (!verifyingRequest) return;
    setSaveError("");

    let payload;
    if (manualMode) {
      const latNum = Number(manualLat);
      const lonNum = Number(manualLon);
      if (
        manualLat.trim() === "" ||
        manualLon.trim() === "" ||
        !Number.isFinite(latNum) ||
        !Number.isFinite(lonNum) ||
        latNum < -90 ||
        latNum > 90 ||
        lonNum < -180 ||
        lonNum > 180
      ) {
        setSaveError(
          "Enter valid finite coordinates: latitude (-90 to 90) and longitude (-180 to 180)."
        );
        return;
      }
      payload = {
        latitude: latNum,
        longitude: lonNum,
        location_precision: manualPrecision,
        location_source: "manual_verified",
        location_verified: true,
      };
    } else {
      const candidate =
        selectedCandidateIdx !== null
          ? geocodeResult?.candidates?.[selectedCandidateIdx]
          : null;
      if (!candidate) {
        setSaveError("Select a geocoding candidate or switch to manual entry.");
        return;
      }
      payload = {
        latitude: candidate.latitude,
        longitude: candidate.longitude,
        location_precision:
          candidate.precision === "unknown" ? "city" : candidate.precision,
        location_source: "geocoding_provider",
        location_verified: true,
      };
    }

    setSavingLocation(true);
    try {
      const updated = await verifyRequestLocation(verifyingRequest.id, payload);
      setBannerMessage(
        `Verified coordinates for "${updated.location_text || updated.location}" (${updated.latitude}, ${updated.longitude}).`
      );
      setVerifyingRequest(null);
      setSelectedLocationKey(updated.normalized_location || null);
      await loadGeoIntelligence();
    } catch (err) {
      setSaveError(err.message || "Failed to save location verification.");
    } finally {
      setSavingLocation(false);
    }
  };

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Geographic Intelligence</h2>
          <p className={workspace.subheading}>
            Spatial relief demand visualization, deterministic hotspot scoring, and
            defensible regional shortage analysis from MongoDB.
          </p>
        </div>
        <button
          type="button"
          className={workspace.secondaryButton}
          onClick={() => loadGeoIntelligence()}
          disabled={isLoading}
        >
          <RefreshIcon size={14} />
          <span>{isLoading ? "Refreshing..." : "Refresh Data"}</span>
        </button>
      </div>

      {bannerMessage ? (
        <div className={workspace.successBanner} role="status">
          <span>{bannerMessage}</span>
          <button
            type="button"
            className={workspace.dismissButton}
            onClick={() => setBannerMessage("")}
          >
            Dismiss
          </button>
        </div>
      ) : null}

      <section className={styles.metricsRow} aria-label="Geographic summary metrics">
        <MetricCard
          label="Located Requests"
          value={overview ? overview.located_requests_count : "—"}
          caption={
            overview
              ? `Out of ${overview.total_matching_requests} matching requests`
              : "Loading coordinate coverage"
          }
          tag="Live DB"
        />
        <MetricCard
          label="Awaiting Verification"
          value={overview ? overview.awaiting_verification_count : "—"}
          caption="Missing coordinates or unverified"
          tag="Review"
        />
        <MetricCard
          label="Demand Hotspots"
          value={overview ? overview.hotspot_count : "—"}
          caption="Locations meeting multi-request score threshold"
          tag="Deterministic"
        />
        <MetricCard
          label="Critical Located"
          value={overview ? overview.critical_located_count : "—"}
          caption="Critical requests plotted on map"
          tag="Priority"
        />
        <MetricCard
          label="Shortage Locations"
          value={overview ? overview.shortage_locations_count : "—"}
          caption="Matched against explicitly located inventory"
          tag="Supply Check"
        />
      </section>

      <section className={workspace.filterPanel} aria-label="Geographic filters">
        <SearchBar
          id="geo-location-filter"
          label="Filter Location"
          value={locationFilter}
          onChange={setLocationFilter}
          placeholder="City, district, or shelter..."
        />
        <FilterDropdown
          id="geo-priority-filter"
          label="Priority"
          value={priorityFilter}
          onChange={setPriorityFilter}
          options={PRIORITY_OPTIONS}
          allLabel="All Priorities"
        />
        <FilterDropdown
          id="geo-category-filter"
          label="Category"
          value={categoryFilter}
          onChange={setCategoryFilter}
          options={CATEGORY_OPTIONS}
          allLabel="All Categories"
        />
        <FilterDropdown
          id="geo-status-filter"
          label="Request Status"
          value={statusFilter}
          onChange={setStatusFilter}
          options={REQUEST_STATUS_OPTIONS}
          allLabel="All Statuses"
        />
        <div className={styles.dateFieldGroup}>
          <label htmlFor="geo-start-date" className={styles.filterLabel}>
            From Date
          </label>
          <input
            id="geo-start-date"
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className={styles.dateInput}
          />
        </div>
        <div className={styles.dateFieldGroup}>
          <label htmlFor="geo-end-date" className={styles.filterLabel}>
            To Date
          </label>
          <input
            id="geo-end-date"
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className={styles.dateInput}
          />
        </div>
        <button
          type="button"
          className={workspace.secondaryButton}
          onClick={handleResetFilters}
        >
          Reset Filters
        </button>
      </section>

      {isLoading && !mapData ? (
        <LoadingState message="Loading geographic aggregations and map markers..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Geographic Intelligence"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadGeoIntelligence()}
        />
      ) : (
        <>
          <section className={styles.mapDetailsGrid} aria-label="Interactive relief map and location details">
            <article className={styles.panelCard}>
              <div className={styles.panelHeader}>
                <div>
                  <h3 className={styles.panelTitle}>Interactive Relief Demand Map</h3>
                  <p className={styles.panelSubtitle}>
                    Showing {mapData?.marker_count ?? 0} plottable location
                    {(mapData?.marker_count ?? 0) === 1 ? "" : "s"} with valid
                    coordinates ({mapData?.unlocated_count ?? 0} unlocated excluded)
                  </p>
                </div>
              </div>
              <ReliefMap
                markers={mapData?.markers || []}
                selectedLocationKey={selectedLocationKey}
                onSelectMarker={(key) => setSelectedLocationKey(key)}
              />
            </article>

            <article className={styles.panelCard} aria-label="Location details">
              <div className={styles.panelHeader}>
                <div>
                  <h3 className={styles.panelTitle}>Location Details</h3>
                  <p className={styles.panelSubtitle}>
                    Hotspot evaluation, demand breakdown, and local supply coverage
                  </p>
                </div>
              </div>

              {selectedRegion ? (
                <div className={styles.detailContent}>
                  <div className={styles.detailTop}>
                    <div>
                      <h4 className={styles.detailLocationName}>
                        {selectedRegion.display_name}
                      </h4>
                      <span className={styles.coordMeta}>
                        {selectedRegion.has_coordinates
                          ? `${selectedRegion.latitude.toFixed(4)}, ${selectedRegion.longitude.toFixed(4)} · ${selectedRegion.location_precision}`
                          : "Coordinates not yet assigned"}
                      </span>
                    </div>
                    <div className={styles.badgeStack}>
                      {selectedRegion.is_hotspot ? (
                        <StatusBadge status="hotspot" />
                      ) : null}
                      <StatusBadge
                        status={
                          selectedRegion.has_coordinates
                            ? selectedRegion.location_verified
                              ? "verified"
                              : "unverified"
                            : "insufficient"
                        }
                        labelOverride={
                          selectedRegion.has_coordinates
                            ? selectedRegion.location_verified
                              ? "Verified Coords"
                              : "Unverified Coords"
                            : "No Coordinates"
                        }
                      />
                    </div>
                  </div>

                  <div className={styles.kpiMiniGrid}>
                    <div className={styles.kpiMiniBox}>
                      <span className={styles.kpiMiniLabel}>Requests</span>
                      <strong className={styles.kpiMiniValue}>
                        {selectedRegion.request_count}
                      </strong>
                    </div>
                    <div className={styles.kpiMiniBox}>
                      <span className={styles.kpiMiniLabel}>Total Units</span>
                      <strong className={styles.kpiMiniValue}>
                        {selectedRegion.total_demand.toLocaleString()}
                      </strong>
                    </div>
                    <div className={styles.kpiMiniBox}>
                      <span className={styles.kpiMiniLabel}>Hotspot Score</span>
                      <strong className={styles.kpiMiniValue}>
                        {selectedRegion.hotspot_score.toFixed(1)} / 100
                      </strong>
                    </div>
                  </div>

                  <div className={styles.detailSection}>
                    <span className={styles.detailSectionTitle}>Priority Distribution</span>
                    <div className={styles.priorityPills}>
                      <span>Critical: {selectedRegion.priority_breakdown.critical}</span>
                      <span>High: {selectedRegion.priority_breakdown.high}</span>
                      <span>Medium: {selectedRegion.priority_breakdown.medium}</span>
                      <span>Low: {selectedRegion.priority_breakdown.low}</span>
                    </div>
                  </div>

                  <div className={styles.detailSection}>
                    <span className={styles.detailSectionTitle}>Most Requested Supplies</span>
                    <ul className={styles.supplyList}>
                      {selectedRegion.main_categories.map((cat) => (
                        <li key={cat.category} className={styles.supplyItem}>
                          <span>{formatCategory(cat.category)}</span>
                          <strong>
                            {cat.quantity.toLocaleString()} units ({cat.request_count} req)
                          </strong>
                        </li>
                      ))}
                    </ul>
                  </div>

                  {selectedHotspot ? (
                    <div className={styles.detailSection}>
                      <span className={styles.detailSectionTitle}>
                        Hotspot Score Explanation
                      </span>
                      <p className={styles.detailExplanation}>
                        {selectedHotspot.explanation}
                      </p>
                      <div className={styles.scoreBreakdownGrid}>
                        <span>
                          Volume: {selectedHotspot.score_breakdown.volume_score}/30
                        </span>
                        <span>
                          Quantity: {selectedHotspot.score_breakdown.quantity_score}/25
                        </span>
                        <span>
                          Severity: {selectedHotspot.score_breakdown.severity_score}/35
                        </span>
                        <span>
                          Growth: {selectedHotspot.score_breakdown.growth_score}/10
                        </span>
                      </div>
                    </div>
                  ) : null}

                  {selectedMarker?.shortage_info ? (
                    <div className={styles.detailSection}>
                      <div className={styles.shortageHeader}>
                        <span className={styles.detailSectionTitle}>
                          Local Supply Comparison
                        </span>
                        <StatusBadge status={selectedMarker.shortage_info.supply_status} />
                      </div>
                      <p className={styles.detailExplanation}>
                        {selectedMarker.shortage_info.note}
                      </p>
                    </div>
                  ) : (
                    <div className={styles.detailSection}>
                      <span className={styles.detailSectionTitle}>
                        Local Supply Comparison
                      </span>
                      <p className={styles.detailExplanation}>
                        Verify location coordinates to link map-ready shortage analysis, or
                        review regional supply status below.
                      </p>
                    </div>
                  )}

                  <div className={styles.detailFooter}>
                    <Link to="/requests" className={workspace.sectionLink}>
                      Open Relief Requests
                    </Link>
                  </div>
                </div>
              ) : (
                <EmptyState
                  title="No location selected"
                  message="Select a marker on the map or click a location row below to inspect regional demand and hotspot scoring."
                />
              )}
            </article>
          </section>

          <section className={styles.panelCard} aria-label="Regional demand summary">
            <div className={styles.panelHeaderRow}>
              <div>
                <h3 className={styles.panelTitle}>Regional Demand & Supply Breakdown</h3>
                <p className={styles.panelSubtitle}>
                  Click any location to inspect hotspot scoring and focus the map when
                  coordinates are available.
                </p>
              </div>
              <div className={styles.regionalSearchBox}>
                <SearchBar
                  id="regional-demand-search"
                  value={regionalSearch}
                  onChange={setRegionalSearch}
                  placeholder="Search aggregated regions..."
                />
              </div>
            </div>

            {filteredLocations.length === 0 ? (
              <EmptyState
                title="No regional demand records"
                message="No relief requests match the current filters."
              />
            ) : (
              <div className={styles.tableWrap}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Location</th>
                      <th>Requests</th>
                      <th>Total Demand</th>
                      <th>Critical</th>
                      <th>Dominant Supply</th>
                      <th>Trend</th>
                      <th>Hotspot Score</th>
                      <th>Coordinates</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredLocations.map((loc) => {
                      const isSelected = loc.location_key === selectedLocationKey;
                      return (
                        <tr
                          key={loc.location_key}
                          className={`${styles.clickableRow} ${isSelected ? styles.selectedRow : ""}`}
                          onClick={() => setSelectedLocationKey(loc.location_key)}
                        >
                          <td className={styles.locationCell}>
                            <strong>{loc.display_name}</strong>
                          </td>
                          <td>{loc.request_count}</td>
                          <td>{loc.total_demand.toLocaleString()} units</td>
                          <td>{loc.priority_breakdown.critical}</td>
                          <td>
                            {loc.dominant_category
                              ? formatCategory(loc.dominant_category)
                              : "—"}
                          </td>
                          <td>
                            <StatusBadge status={loc.demand_trend} />
                          </td>
                          <td>
                            <div className={styles.hotspotCell}>
                              <span>{loc.hotspot_score.toFixed(1)}</span>
                              {loc.is_hotspot ? <StatusBadge status="hotspot" /> : null}
                            </div>
                          </td>
                          <td>
                            <StatusBadge
                              status={
                                loc.has_coordinates
                                  ? loc.location_verified
                                    ? "verified"
                                    : "unverified"
                                  : "insufficient"
                              }
                              labelOverride={
                                loc.has_coordinates
                                  ? loc.location_verified
                                    ? "Verified"
                                    : "Unverified"
                                  : "Missing"
                              }
                            />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className={styles.panelCard} aria-label="Unlocated requests">
            <div className={styles.panelHeader}>
              <div>
                <h3 className={styles.panelTitle}>
                  Unlocated Requests ({mapData?.unlocated_count ?? 0})
                </h3>
                <p className={styles.panelSubtitle}>
                  Requests missing valid coordinates are excluded from the map. Review
                  Nominatim matches or verify coordinates manually before plotting.
                </p>
              </div>
            </div>

            {!mapData?.unlocated_requests?.length ? (
              <EmptyState
                title="All matching requests have coordinates"
                message="Every relief request in the current view has valid geographic coordinates."
              />
            ) : (
              <div className={styles.tableWrap}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Request ID</th>
                      <th>Original Location Text</th>
                      <th>Priority</th>
                      <th>Category</th>
                      <th>Quantity</th>
                      <th>Request Status</th>
                      <th>Created</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {mapData.unlocated_requests.map((req) => (
                      <tr key={req.id}>
                        <td className={styles.monoCell}>{shortId(req.id)}</td>
                        <td>{req.location_text}</td>
                        <td>
                          <PriorityBadge priority={req.priority} />
                        </td>
                        <td>{formatCategory(req.category)}</td>
                        <td>
                          {req.quantity.toLocaleString()} {req.unit}
                        </td>
                        <td>
                          <StatusBadge status={req.status} />
                        </td>
                        <td>{formatDateTime(req.created_at)}</td>
                        <td>
                          <button
                            type="button"
                            className={workspace.secondaryButton}
                            onClick={() => openVerificationModal(req)}
                          >
                            Geocode & Verify
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <Modal
        isOpen={Boolean(verifyingRequest)}
        onClose={closeVerificationModal}
        title="Verify Request Location Coordinates"
        description={
          verifyingRequest
            ? `Original location text: "${verifyingRequest.location_text}". Preserves user text and stores reviewed coordinates.`
            : ""
        }
        footer={
          <div className={styles.modalFooterActions}>
            <button
              type="button"
              className={workspace.secondaryButton}
              onClick={closeVerificationModal}
              disabled={savingLocation}
            >
              Cancel
            </button>
            <button
              type="button"
              className={workspace.primaryButton}
              onClick={handleSaveVerification}
              disabled={savingLocation}
            >
              {savingLocation ? "Saving..." : "Confirm & Save Coordinates"}
            </button>
          </div>
        }
      >
        {verifyingRequest ? (
          <div className={styles.modalBody}>
            <div className={styles.modeToggleRow}>
              <button
                type="button"
                className={
                  !manualMode ? workspace.primaryButton : workspace.secondaryButton
                }
                onClick={() => {
                  setManualMode(false);
                  setSaveError("");
                }}
              >
                Nominatim Lookup
              </button>
              <button
                type="button"
                className={
                  manualMode ? workspace.primaryButton : workspace.secondaryButton
                }
                onClick={() => {
                  setManualMode(true);
                  setSaveError("");
                }}
              >
                Manual Coordinates
              </button>
            </div>

            {!manualMode ? (
              <div className={styles.lookupPanel}>
                <form onSubmit={handleRunGeocodeLookup} className={styles.lookupForm}>
                  <label htmlFor="geocode-query-input" className={styles.modalLabel}>
                    Location Query (OpenStreetMap Nominatim)
                  </label>
                  <div className={styles.lookupInputRow}>
                    <input
                      id="geocode-query-input"
                      type="text"
                      value={geocodeQuery}
                      onChange={(e) => setGeocodeQuery(e.target.value)}
                      className={styles.textInput}
                      placeholder="e.g., Ludhiana, Punjab, India"
                    />
                    <button
                      type="submit"
                      className={workspace.primaryButton}
                      disabled={geocodeLoading}
                    >
                      {geocodeLoading ? "Looking up..." : "Lookup"}
                    </button>
                  </div>
                </form>

                {geocodeError ? (
                  <p className={styles.errorText} role="alert">
                    {geocodeError}
                  </p>
                ) : null}

                {geocodeResult ? (
                  <div className={styles.geocodeResultsBox}>
                    <p className={styles.geocodeSummary}>
                      <strong>Status:</strong> {geocodeResult.status}
                      {geocodeResult.cached ? " (cached)" : ""} — {geocodeResult.message}
                    </p>

                    {geocodeResult.candidates.length > 0 ? (
                      <div className={styles.candidateList} role="radiogroup" aria-label="Geocoding candidates">
                        {geocodeResult.candidates.map((cand, idx) => (
                          <label
                            key={`${cand.latitude}-${cand.longitude}-${idx}`}
                            className={`${styles.candidateOption} ${
                              selectedCandidateIdx === idx ? styles.candidateSelected : ""
                            }`}
                          >
                            <input
                              type="radio"
                              name="geocode-candidate"
                              checked={selectedCandidateIdx === idx}
                              onChange={() => setSelectedCandidateIdx(idx)}
                            />
                            <div className={styles.candidateInfo}>
                              <span className={styles.candidateName}>
                                {cand.display_name}
                              </span>
                              <span className={styles.candidateMeta}>
                                {cand.latitude.toFixed(5)}, {cand.longitude.toFixed(5)} · Precision:{" "}
                                {cand.precision}
                              </span>
                            </div>
                          </label>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : (
              <div className={styles.manualFormGrid}>
                <div>
                  <label htmlFor="manual-lat-input" className={styles.modalLabel}>
                    Latitude (-90 to 90)
                  </label>
                  <input
                    id="manual-lat-input"
                    type="number"
                    step="any"
                    value={manualLat}
                    onChange={(e) => setManualLat(e.target.value)}
                    placeholder="e.g., 30.9010"
                    className={styles.textInput}
                  />
                </div>
                <div>
                  <label htmlFor="manual-lon-input" className={styles.modalLabel}>
                    Longitude (-180 to 180)
                  </label>
                  <input
                    id="manual-lon-input"
                    type="number"
                    step="any"
                    value={manualLon}
                    onChange={(e) => setManualLon(e.target.value)}
                    placeholder="e.g., 75.8573"
                    className={styles.textInput}
                  />
                </div>
                <div className={styles.manualPrecisionField}>
                  <label htmlFor="manual-precision-select" className={styles.modalLabel}>
                    Precision Tier
                  </label>
                  <select
                    id="manual-precision-select"
                    value={manualPrecision}
                    onChange={(e) => setManualPrecision(e.target.value)}
                    className={styles.textInput}
                  >
                    {PRECISION_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            {saveError ? (
              <p className={styles.errorText} role="alert">
                {saveError}
              </p>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
