namespace SelfTest.Vulnerable;

/// <summary>Sample built against the vulnerable Newtonsoft.Json 12.0.3 pin (NU1903).</summary>
public sealed class VulnerableSamples
{
    /// <summary>Serializes a fixed payload.</summary>
    /// <returns>The JSON payload.</returns>
    public static string Serialize() => Newtonsoft.Json.JsonConvert.SerializeObject(new { Value = 1 });
}
